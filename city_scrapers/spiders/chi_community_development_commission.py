import re
from datetime import datetime

from city_scrapers_core.constants import NOT_CLASSIFIED
from city_scrapers_core.spiders import CityScrapersSpider
from dateutil.parser import parse as dateutil_parse
from scrapy import Selector


class ChiCommunityDevelopmentCommissionSpider(CityScrapersSpider):
    name = "chi_community_development_commission"
    agency = "Chicago Community Development Commission"
    timezone = "America/Chicago"
    start_urls = [
        "https://www.chicago.gov/city/en/depts/dcd/community-development-commission/meetings--agendas-and-video-archives.html?wcmmode=disabled"  # noqa
    ]
    custom_settings = {
        "ROBOTSTXT_OBEY": False,
        "DEFAULT_REQUEST_HEADERS": {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",  # noqa
            "Accept-Language": "en-US,en;q=0.9",
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36",  # noqa
        },
    }

    def parse(self, response):
        """Parse the listing page and yield a request for each detail page.

        Reads the current year's table first, then the past years' accordion cards.
        """
        heading = response.xpath('//h3[contains(., "Meeting Schedule")]')
        heading_text = heading.xpath("string()").get(default="").strip()
        current_year = self._parse_year(heading_text)
        current_table = heading.xpath("following::table[1]")
        yield from self._parse_year_details(response, current_table, current_year)
        yield from self._parse_past_years(response)

    def _parse_past_years(self, response):
        """Yield detail-page requests from each past year's accordion card."""
        for card in response.css(".accordion-item.card"):
            year_table = card.css("table")
            card_text = card.css(".cds-accordion-title::text").get(default="")
            year = self._parse_year(card_text)
            yield from self._parse_year_details(response, year_table, year)

    def _parse_year_details(self, response, year_table, year):
        """Yield a detail-page request for each meeting in a year's table.

        Meetings inside a cell are separated by <br> tags. Only links ending in
        ".html" are followed. Meetings with no such link (canceled ones, and
        older ones that link to PDF, video or Word files) are skipped for now.
        """
        for cell in year_table.css("td"):
            pieces = re.split(r"<br\s*/?>", cell.get())
            for piece in pieces:
                detail_url = Selector(text=piece).css("a::attr(href)").get()
                texts = Selector(text=piece).css("*::text").getall()
                item_text = " ".join(" ".join(texts).split())
                if not item_text:
                    continue
                if detail_url and detail_url.endswith(".html"):
                    yield response.follow(
                        detail_url,
                        callback=self._parse_detail,
                        cb_kwargs={"item_text": item_text, "year": year},
                    )

    def _parse_detail(self, response, item_text, year):
        """Parse the title, location and start time from a meeting's detail page.

        item_text and year are passed from the listing page through cb_kwargs.
        Meetings with no start time are skipped for now (see the TODO in
        _parse_start). The results are printed as a temporary check.
        """
        title = self._parse_title(response)
        held = response.xpath('//main//p[contains(., "held at")]')
        texts = held.css("*::text").getall()
        held_text = " ".join(" ".join(texts).split())
        location = self._parse_location(held_text)
        start_time = self._parse_start(held_text, year)
        link_texts = ["Agenda", "Video", "Minutes"]
        links = []
        for l_text in link_texts:
            links = links + self._parse_links(l_text, response)
        if start_time is None:
            return None
        print("DETAIL:", start_time, title, "location: ", location, links)

    def _parse_year(self, heading_text):
        """Return the 4-digit year found in the text, or None if there isn't one."""
        match = re.search(r"\d{4}", heading_text)
        if match is None:
            return None
        return int(match.group())

    def _parse_title(self, response):
        """Return the page heading (the <h1> inside <main>), or "" if missing."""
        title = response.css("main h1::text").get(default="").strip()
        return title

    def _parse_description(self, item):
        """Parse or generate meeting description."""
        return ""

    def _parse_classification(self, item):
        """Parse or generate classification from allowed options."""
        return NOT_CLASSIFIED

    def _parse_start(self, held_text, year):
        """Return the meeting's start datetime from the "held at" sentence.

        The date (e.g. "Jan. 13") is combined with the year from the listing page.
        If the sentence has no time, the date is returned at midnight. Returns
        None if the sentence has no date.
        """
        date_match = re.search(r"[A-Z][a-z]{2,8}\.?\s+\d{1,2}", held_text)
        time_match = re.search(r"\d{1,2}(?::\d{2})?\s*[ap]\.m\.", held_text)
        if date_match is None:
            # TODO: March-May 2024 detail pages use a different layout with no
            # "held at" sentence, so start is None for them. Handle separately
            # (date from item_text on the listing page; time from the agenda?).
            return None
        held_date = dateutil_parse(f"{date_match.group()} {year}")
        if time_match is None:
            return held_date
        held_time = dateutil_parse(time_match.group()).time()
        return datetime.combine(held_date.date(), held_time)

    def _parse_end(self, item):
        """Parse end datetime as a naive datetime object. Added by pipeline if None."""
        return None

    def _parse_time_notes(self, item):
        """Parse any additional notes on the timing of the meeting."""
        return ""

    def _parse_all_day(self, item):
        """Parse or generate all-day status. Defaults to False."""
        return False

    def _parse_location(self, held_text):
        """Return City Hall as the meeting location.

        The address is always City Hall's street address. If the "held at"
        sentence names a room (e.g. "Room 1103" or "Council Chambers"), the room
        is added to the name, e.g. "City Hall, Room 1103".
        """
        location_match = re.search(r"Room\s+\w+|Council Chambers", held_text)
        _address = "121 N LaSalle St, Chicago, IL 60602"
        if location_match is None:
            return {
                "address": _address,
                "name": "City Hall",
            }
        return {
            "address": _address,
            "name": f"City Hall, {location_match.group()}",
        }

    def _parse_links(self, link_title, response):
        """Return the link titled link_title from the bottom of the detail page.

        Looks in the last paragraph of <main> (e.g. "Agenda | Video | Minutes") and
        returns a one-item list like [{"href": "https://...", "title": "Agenda"}],
        with the href made absolute. Returns an empty list if the page has no such
        link.
        """
        content = response.xpath(
            "(//main//p)[last()]/a[contains(., $text)]", text=link_title
        )
        if not content:
            return []
        link = content.attrib.get("href")
        link = response.urljoin(link)
        return [{"href": link, "title": link_title}]

    def _parse_source(self, response):
        """Parse or generate source."""
        return response.url
