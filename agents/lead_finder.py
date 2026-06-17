import urllib.parse
import requests
from bs4 import BeautifulSoup
from agents.base_agent import BaseAgent


class LeadFinderAgent(BaseAgent):
    def __init__(self):
        super().__init__()
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        })

    def search(self, icp_profile, max_leads=10):
        all_leads = []
        seen_urls = set()

        job_titles = icp_profile.get("job_titles", [])
        pain_points = icp_profile.get("pain_points", [])
        platforms = icp_profile.get("platforms", [])
        personas = icp_profile.get("buyer_personas", [])

        queries = self._build_queries(job_titles, pain_points, platforms, personas)

        for query in queries:
            reddit_posts = self._search_reddit(query, max_leads - len(all_leads))
            for post in reddit_posts:
                url = post.get("url", "")
                if url and url not in seen_urls:
                    seen_urls.add(url)
                    enriched = self._enrich_lead_from_post(post)
                    all_leads.append(enriched)
                if len(all_leads) >= max_leads:
                    break
            if len(all_leads) >= max_leads:
                break

        if len(all_leads) < max_leads:
            for query in queries:
                ddg_results = self._search_duckduckgo(query, max_leads - len(all_leads))
                for result in ddg_results:
                    url = result.get("url", "")
                    if url and url not in seen_urls:
                        seen_urls.add(url)
                        all_leads.append(result)
                    if len(all_leads) >= max_leads:
                        break
                if len(all_leads) >= max_leads:
                    break

        for lead in all_leads:
            if not lead.get("title", "").strip():
                extracted_name, extracted_company, extracted_title = self._extract_lead_info(
                    lead.get("title", ""), lead.get("snippet", "")
                )
                if extracted_title:
                    lead["title"] = extracted_title
                if not lead.get("name", "").strip() and extracted_name:
                    lead["name"] = extracted_name
                if not lead.get("company", "").strip() and extracted_company:
                    lead["company"] = extracted_company

        return all_leads

    def _build_queries(self, job_titles, pain_points, platforms, personas):
        queries = []

        for persona in personas:
            where = persona.get("where_to_find", "")
            if where and len(queries) < 4:
                queries.append(where)

        terms = []
        if job_titles:
            terms.extend(job_titles[:2])
        if pain_points:
            terms.extend(pain_points[:2])

        for term in terms[:4]:
            if term not in queries:
                queries.append(term)

        platform_lower = [p.lower() for p in platforms]
        if "reddit" in platform_lower:
            for title in job_titles[:2]:
                q = f"{title} site:reddit.com"
                if q not in queries:
                    queries.append(q)

        if not queries:
            queries = ["professional remote work"]
            if job_titles:
                queries = job_titles[:1]

        return queries[:6]

    def _search_reddit(self, query, max_results=5):
        results = []
        try:
            resp = self.session.get(
                "https://old.reddit.com/search",
                params={"q": query, "sort": "relevance", "t": "year", "type": "link"},
                timeout=15,
            )
            if resp.status_code != 200:
                return []
        except requests.RequestException:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        post_results = [
            r for r in soup.select("div.search-result")
            if r.get("data-fullname", "").startswith("t3_")
        ]

        for post in post_results[:max_results]:
            title_el = (
                post.select_one("a.search-title")
                or post.select_one("a.title")
                or post.select_one("a.search-link")
            )
            author_el = post.select_one("a.author")
            subreddit_el = post.select_one("a.search-subreddit-link")
            comments_el = post.select_one("a.search-comments")

            if not title_el:
                continue

            author = author_el.get_text(strip=True) if author_el else ""
            subreddit = subreddit_el.get_text(strip=True) if subreddit_el else ""
            snippet = post.select_one("div.search-result-body")
            snippet_text = snippet.get_text(strip=True)[:300] if snippet else ""

            results.append({
                "title": title_el.get_text(strip=True),
                "url": title_el.get("href", ""),
                "snippet": snippet_text,
                "platform_found": "reddit",
                "name": author,
                "company": subreddit,
                "title": "",
            })

        return results

    def _enrich_lead_from_post(self, lead):
        url = lead.get("url", "")
        if not url or "reddit.com" not in url or not url.startswith("http"):
            return lead

        try:
            if not url.endswith("/"):
                url += "/"
            resp = self.session.get(url, timeout=10)
            if resp.status_code != 200:
                return lead
        except requests.RequestException:
            return lead

        soup = BeautifulSoup(resp.text, "html.parser")

        if not lead.get("name"):
            author_el = soup.select_one("p.tagline a.author")
            if author_el:
                lead["name"] = author_el.get_text(strip=True)

        body_el = soup.select_one("div.expando") or soup.select_one("div.md")
        if body_el and not lead.get("snippet"):
            lead["snippet"] = body_el.get_text(strip=True)[:300]

        if not lead.get("name") and not lead.get("company"):
            lead["name"], lead["company"], lead["title"] = self._extract_lead_info(
                lead.get("title", ""), lead.get("snippet", "")
            )

        return lead

    def _search_duckduckgo(self, query, num_results=5):
        results = []
        try:
            resp = self.session.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query},
                timeout=15,
            )
            if resp.status_code != 200:
                return []
        except requests.RequestException:
            return []

        soup = BeautifulSoup(resp.text, "html.parser")
        for item in soup.select(".result")[:num_results]:
            title_el = item.select_one(".result__title a") or item.select_one("a.result__a")
            snippet_el = item.select_one(".result__snippet") or item.select_one("a.result__snippet")
            if title_el:
                results.append({
                    "title": title_el.get_text(strip=True),
                    "url": title_el.get("href", ""),
                    "snippet": snippet_el.get_text(strip=True) if snippet_el else "",
                    "platform_found": "duckduckgo",
                })
        return results

    def _extract_lead_info(self, title_text, snippet_text):
        combined = f"{title_text} {snippet_text}".strip()
        if not combined:
            return "", "", ""

        system = (
            "Extract from the given text: a person's name, their company name, and their job title. "
            "Return ONLY a valid JSON object with keys: name, company, title. "
            "If any field cannot be determined, set it to an empty string."
        )
        try:
            result = self.ask_gpt_json(system, combined, temperature=0.3, max_tokens=300)
            return (
                result.get("name", ""),
                result.get("company", ""),
                result.get("title", ""),
            )
        except Exception:
            return "", "", ""