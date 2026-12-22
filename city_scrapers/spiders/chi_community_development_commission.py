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
        """Parse the listing page and yield requests and Meetings.

        Yields a request for each meeting with a detail page, and a Meeting for
        each one without (see _parse_year_details). Reads the current year's table
        first, then the past years' accordion cards.
        Only meetings from the last lookback_years years are kept. The cutoff date
        is worked out here in Chicago time, on every run, so the window moves
        forward on its own; it is passed down to _parse_year_details.
        If the "Meeting Schedule" heading is missing, a warning is logged and the
        past years are still read.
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
        """Yield requests and Meetings from each past year's accordion card.

        Each card's table is handled by _parse_year_details, which skips meetings
        older than cutoff_date. Logs a warning and yields nothing if no cards are
        found.
        """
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
        """Yield a request or a Meeting for each meeting in a year's table.

        Meetings inside a cell are separated by <br> tags. Each meeting's date is
        read from the listing text and the table's year. A meeting with no date,
        or one older than cutoff_date (see parse), is skipped before any detail
        page is requested. A meeting whose link ends in ".html" has a detail page,
        so a request to it is yielded. Any other meeting (canceled ones, and older
        ones that link to PDF or video files) is built from the listing: start at
        midnight with a time note, City Hall as the location and links from the
        meeting's own <a> tags (see _parse_links).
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
                        self._parse_title(),
                        response,
                        item_text,
                        start_time,
                        self._parse_time_notes(""),
                        self._parse_location(""),
                        self._parse_links(response, item.css("a")),
                    )

    def _parse_detail(self, response, item_text, year):
        """Parse the start, time notes, location and links from a detail page.

        item_text (the meeting's date on the listing page, e.g. "Jan. 13") and
        year are passed from the listing page through cb_kwargs. The links are the
        <a> tags in the last paragraph of <main> (e.g. "Agenda | Video | Minutes").
        If the start can't be parsed, a warning is logged and the meeting is
        skipped. Otherwise the Meeting is yielded.
        """
        title = self._parse_title()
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
            title, response, item_text, start_time, time_notes, location, links
        )

    def _parse_year(self, heading_text):
        """Return the 4-digit year found in the text, or None if there isn't one."""
        match = re.search(r"\d{4}", heading_text)
        if match is None:
            return None
        return int(match.group())

    def _build_meeting(
        self, title, response, item_text, start_time, time_notes, location, links
    ):
        """Return a Meeting from the parsed values, with its status and id set.

        response is the page the meeting comes from (detail page or listing); its
        URL is used as the source. item_text is the listing text, which
        _get_status checks for "Canceled". end is left as None, so the pipeline
        sets it to two hours after start.
        """
        meeting = Meeting(
            title=title,
            description="",
            classification=self._parse_classification(),
            start=start_time,
            end=None,  # pipeline adds +2 hours
            all_day=False,
            time_notes=time_notes,
            location=location,
            links=links,
            source=self._parse_source(response),
        )
        meeting["status"] = self._get_status(meeting, text=item_text)
        meeting["id"] = self._get_id(meeting)
        return meeting

    def _parse_title(self):
        """Return the meeting title, which is the same for every meeting.

        The page's <h1> isn't used because it starts with the month and year
        (e.g. "January 2026 Community Development Commission Hearing"), which is
        already in start, and its last word varies ("Hearing" or "meeting").
        """
        title = "Community Development Commission"
        return title

    def _handle_error(self, failure):
        """Log a detail-page request that failed.

        Scrapy calls this instead of _parse_detail when the request fails, e.g. a
        404 or 403 response, a timeout or a DNS error. The listing-page values
        (item_text and year) are in failure.request.cb_kwargs.
        """
        self.logger.error(
            "Detail page failed: %s (%s)", failure.request.url, repr(failure.value)
        )

    def _parse_classification(self):
        """Return COMMISSION, the classification for every meeting of this agency."""
        return COMMISSION

    def _parse_start(self, item_text, held_text, year):
        """Return the meeting's start datetime.

        The date comes from item_text on the listing page (e.g. "Jan. 13") and is
        combined with the table's year. The time (e.g. "1:30 p.m.") comes from the
        detail page's "held at" sentence. If there is no time, the date is returned
        at midnight (see _parse_time_notes). Returns None if item_text has no date,
        or if the date or time can't be read (a warning is logged).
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
        """Return a note when the detail page doesn't give a start time.

        If the "held at" sentence has a time, returns an empty string. If not
        (e.g. the March-May 2024 pages), the start is set to midnight, so the note
        asks the reader to check the meeting source and attachments for the time.
        """
        time_match = re.search(r"\d{1,2}(?::\d{2})?\s*[ap]\.m\.", held_text)
        if time_match is None:
            return (
                "Please check the meeting source and attachments for the meeting's"
                " start time details."
            )
        return ""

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

    def _parse_links(self, response, anchors):
        """Return the Agenda, Minutes and Video links found in anchors.

        anchors is one meeting's <a> tags, selected by the caller from a detail
        page or from the listing. Each tag is matched by its text. Returns a list
        like [{"href": "https://...", "title": "Agenda"}, ...], always in the order
        Agenda, Minutes, Video, with each href made absolute using response. A link
        that is missing or has no href is left out, so the list can be shorter
        (e.g. no Minutes) or empty (e.g. for a canceled meeting).
        """
        link_texts = ["Agenda", "Minutes", "Video"]
        links = []
        for link_title in link_texts:
            content = anchors.xpath("(self::a[contains(., $text)])", text=link_title)
            if content:
                link = content.attrib.get("href")
                if link:
                    link = response.urljoin(link)
                    links.append({"href": link, "title": link_title})
        return links

    def _parse_source(self, response):
        """Return the page's URL as the meeting's source.

        This is the detail page for meetings that have one, and the listing page
        for the others.
        """
        return response.url
