import re
from datetime import datetime
from zoneinfo import ZoneInfo

from city_scrapers_core.constants import COMMISSION
from city_scrapers_core.items import Meeting
from city_scrapers_core.spiders import CityScrapersSpider
from dateutil.parser import parse as dateutil_parse
from dateutil.relativedelta import relativedelta
from scrapy import Selector


class ChiCommunityDevelopmentCommissionSpider(CityScrapersSpider):
    name = "chi_community_development_commission"
    agency = "Chicago Community Development Commission"
    timezone = "America/Chicago"
    lookback_years = 5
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
        """Parse the current year's table, then the past years' tables.

        The cutoff is worked out on every run, so the lookback window keeps moving.
        """
        now = datetime.now(ZoneInfo(self.timezone)).replace(tzinfo=None)
        cutoff_date = now - relativedelta(years=self.lookback_years)
        heading = response.xpath('//h3[contains(., "Meeting Schedule")]')
        if not heading:
            self.logger.warning(
                "Meeting Schedule heading not found on %s; layout may have changed",
                response.url,
            )
        heading_text = heading.xpath("string()").get(default="").strip()
        current_year = self._parse_year(heading_text)
        current_table = heading.xpath("following::table[1]")
        yield from self._parse_year_details(
            response, current_table, current_year, cutoff_date
        )
        yield from self._parse_past_years(response, cutoff_date)

    def _parse_past_years(self, response, cutoff_date):
        """Parse the table inside each past year's accordion card."""
        cards = response.css(".accordion-item.card")
        if not cards:
            self.logger.warning(
                "Past-year accordion cards not found on %s; layout may have changed",
                response.url,
            )
            return
        for card in cards:
            year_table = card.css("table")
            card_text = card.css(".cds-accordion-title::text").get(default="")
            year = self._parse_year(card_text)
            yield from self._parse_year_details(response, year_table, year, cutoff_date)

    def _parse_year_details(self, response, year_table, year, cutoff_date):
        """Yield a detail-page request or a Meeting for each date in a year's table.

        Dates without a detail page (canceled or older) are built from the listing.
        """
        for cell in year_table.css("td"):
            pieces = re.split(r"<br\s*/?>", cell.get())
            for piece in pieces:
                item = Selector(text=piece)
                detail_url = item.css("a::attr(href)").get()
                texts = item.css("*::text").getall()
                item_text = " ".join(" ".join(texts).split())
                if not item_text:
                    continue
                start_time = self._parse_start(item_text, "", year)
                if start_time is None or start_time < cutoff_date:
                    continue
                if detail_url and detail_url.endswith(".html"):
                    yield response.follow(
                        detail_url,
                        callback=self._parse_detail,
                        errback=self._handle_error,
                        cb_kwargs={"item_text": item_text, "year": year},
                    )
                else:
                    yield self._build_meeting(
                        response,
                        item_text,
                        start_time,
                        self._parse_time_notes(""),
                        self._parse_location(""),
                        self._parse_links(response, item.css("a")),
                    )

    def _parse_detail(self, response, item_text, year):
        """Yield a Meeting from a detail page, using the date text from the listing."""
        held = response.xpath('//main//p[contains(., "held at")]')
        texts = held.css("*::text").getall()
        held_text = " ".join(" ".join(texts).split())
        location = self._parse_location(held_text)
        start_time = self._parse_start(item_text, held_text, year)
        time_notes = self._parse_time_notes(held_text)
        anchors = response.xpath("(//main//p)[last()]/a")
        links = self._parse_links(response, anchors)
        if start_time is None:
            self.logger.warning("Could not parse start for %s", response.url)
            return
        yield self._build_meeting(
            response, item_text, start_time, time_notes, location, links
        )

    def _parse_year(self, heading_text):
        """Return the 4-digit year found in the text, or None if there isn't one."""
        match = re.search(r"\d{4}", heading_text)
        if match is None:
            return None
        return int(match.group())

    def _build_meeting(
        self, response, item_text, start_time, time_notes, location, links
    ):
        """Return a Meeting with its status and id set.

        The title is fixed because the detail page's <h1> includes the month and year.
        """
        meeting = Meeting(
            title="Community Development Commission",
            description="",
            classification=COMMISSION,
            start=start_time,
            end=None,  # pipeline adds +2 hours
            all_day=False,
            time_notes=time_notes,
            location=location,
            links=links,
            source=response.url,
        )
        meeting["status"] = self._get_status(meeting, text=item_text)
        meeting["id"] = self._get_id(meeting)
        return meeting

    def _handle_error(self, failure):
        """Log a detail-page request that failed."""
        self.logger.error(
            "Detail page failed: %s (%s)", failure.request.url, repr(failure.value)
        )

    def _parse_start(self, item_text, held_text, year):
        """Return the listing date with the detail page's time, or midnight if none.

        Returns None if the date or time can't be read.
        """
        date_match = re.search(r"[A-Z][a-z]{2,8}\.?\s+\d{1,2}", item_text)
        time_match = re.search(r"\d{1,2}(?::\d{2})?\s*[ap]\.m\.", held_text)
        if date_match is None:
            return None
        try:
            held_date = dateutil_parse(f"{date_match.group()} {year}")
            if time_match is None:
                return held_date
            held_time = dateutil_parse(time_match.group()).time()
        except ValueError:
            self.logger.warning("Could not read date or time: %s", held_text)
            return None
        return datetime.combine(held_date.date(), held_time)

    def _parse_time_notes(self, held_text):
        """Return a note if there is no start time, because start is then midnight."""
        time_match = re.search(r"\d{1,2}(?::\d{2})?\s*[ap]\.m\.", held_text)
        if time_match is None:
            return (
                "Please check the meeting source and attachments for the meeting's"
                " start time details."
            )
        return ""

    def _parse_location(self, held_text):
        """Return City Hall, adding the room to the name if there is one."""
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

    def _parse_links(self, response, anchors):
        """Return the Agenda, Minutes and Video links, in that order, from <a> tags."""
        link_texts = ["Agenda", "Minutes", "Video"]
        links = []
        for link_title in link_texts:
            content = anchors.xpath(
                "(self::a[contains(., $text) or contains(@href, $text)])",
                text=link_title,
            )
            if content:
                link = content.attrib.get("href")
                if link:
                    link = response.urljoin(link)
                    links.append({"href": link, "title": link_title})
        return links
