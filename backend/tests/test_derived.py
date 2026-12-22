"""Facts computed in code from a synthetic profile; today is always frozen."""
from datetime import date

import pytest

from app.career import derived, geography
from app.career.derived import derived_facts, merged_months, parse_month
from tests.test_career import fact, make_profile

TODAY = date(2026, 12, 22)


def entry(id, start, end, kind="work", org="Org", text="Did work."):
    return dict(id=id, org=org, kind=kind, role="Engineer", start=start, end=end, bullets=[fact(f"{id}-b", text)])


def test_parse_month_forms():
    t = TODAY
    assert parse_month("Aug 2024", today=t, role="start") == (2024, 8)
    assert parse_month("September 2021", today=t, role="start") == (2021, 9)
    assert parse_month("2024-03", today=t, role="start") == (2024, 3)
    assert parse_month("03/2024", today=t, role="start") == (2024, 3)
    assert parse_month("tháng 8/2024", today=t, role="start") == (2024, 8)
    assert parse_month("2024년 8월", today=t, role="start") == (2024, 8)
    for word in ("Present", "now", "current", "hiện tại", "현재"):
        assert parse_month(word, today=t, role="end") == (2026, 12)
    assert parse_month("2020", today=t, role="start") == (2020, 12)
    assert parse_month("2020", today=t, role="end") == (2020, 1)
    assert parse_month("soon", today=t, role="start") is None


def test_merged_months_counts_overlap_once():
    assert merged_months([((2020, 1), (2020, 12)), ((2020, 6), (2021, 6))]) == 18
    assert merged_months([((2020, 1), (2020, 1)), ((2020, 3), (2020, 3))]) == 2


def test_overlapping_entries_and_present_use_today():
    profile = make_profile(experience=[entry("w1", "Jan 2024", "Present"), entry("w2", "Jan 2025", "Jun 2025"),
                                       entry("r1", "Jan 2023", "Dec 2023", kind="research")])
    facts = derived_facts(profile, today=TODAY)
    experience = facts["calc:years:experience"]
    assert experience["value"]["months"] == 48 and experience["numbers"] == {"4", "4.0"}
    assert not experience["unsure"]
    assert facts["calc:years:work"]["value"]["months"] == 36
    assert "not recorded" in facts["calc:years:work"]["text"]
    assert facts["calc:years:research"]["value"]["months"] == 12
    later = derived_facts(profile, today=date(2027, 12, 22))
    assert later["calc:years:experience"]["value"]["floor"] == 5


def test_lone_years_are_clamped_and_unsure_and_unparseable_dates_skip_the_entry():
    profile = make_profile(experience=[entry("w1", "2022", "2022"), entry("w2", "2020", "2021")])
    facts = derived_facts(profile, today=TODAY)
    work = facts["calc:years:work"]
    # 2022-2022 clamps to one month; 2020-2021 is Dec 2020..Jan 2021 (2 months).
    assert work["value"]["months"] == 3 and work["unsure"]
    profile = make_profile(experience=[entry("w1", "Jan 2024", "Dec 2024"), entry("w2", "someday", "later")])
    facts = derived_facts(profile, today=TODAY)
    assert facts["calc:years:work"]["basis_ids"] == ["w1"] and facts["calc:years:work"]["unsure"]


def test_numbers_whitelist_excludes_months_and_start_years():
    profile = make_profile(experience=[entry("w1", "Mar 2023", "Present")])
    facts = derived_facts(profile, today=TODAY)
    numbers = facts["calc:years:experience"]["numbers"]
    assert numbers == {"3", "3.8"}
    assert not numbers & {"45", "46", "2023", "2026", "12"}
    assert "calc:today" not in facts


def test_skill_years_come_only_from_mentioning_entries_and_are_lower_bounds():
    profile = make_profile(
        skills=[dict(group="Coding", items=["Python", "Rust", "C++"])],
        experience=[entry("w1", "Jan 2022", "Dec 2023", text="Built services in Python."),
                    entry("w2", "Jan 2024", "Present", text="Wrote C++ kernels.")],
        projects=[dict(id="p1", name="Tool", start="Jan 2021", end="Jun 2021",
                       bullets=[fact("p1-b", "A Rust command line tool.")])])
    facts = derived_facts(profile, today=TODAY)
    python = facts["calc:years:skill:python"]
    assert python["basis_ids"] == ["w1"] and python["value"]["months"] == 24 and python["lower_bound"]
    assert not python["unsure"]
    assert facts["calc:years:skill:cplusplus"]["basis_ids"] == ["w2"]
    rust = facts["calc:years:skill:rust"]
    assert rust["unsure"] and rust["lower_bound"]


def test_highest_completed_skips_in_progress_degree():
    profile = make_profile(education=[
        dict(id="bsc", school="Alpha University", degree="BSc Computer Science", start="Sep 2018", end="Jun 2022"),
        dict(id="msc", school="Beta University", degree="MSc Data Science", start="Sep 2025", end="Present",
             expected_end="Aug 2027")])
    facts = derived_facts(profile, today=TODAY)
    assert facts["calc:education:highest_completed"]["value"]["level"] == "bachelor"
    progress = facts["calc:education:in_progress"]
    assert progress["value"] == dict(level="master", school="Beta University", expected_end="Aug 2027")
    assert derived.degree_level("Thạc sĩ Khoa học") == "master" and derived.degree_level("학사") == "bachelor"
    assert derived.degree_level("전문학사") == "associate"


def test_current_notes_research_only():
    profile = make_profile(experience=[entry("r1", "Jan 2025", "Present", kind="research"),
                                       entry("w1", "Jan 2022", "Dec 2024")])
    facts = derived_facts(profile, today=TODAY)
    assert "only ongoing entry is research" in facts["calc:current"]["text"]
    assert facts["calc:current"]["numbers"] == set()
    assert facts["calc:recent_work"]["basis_ids"] == ["w1"]


@pytest.fixture
def cities(monkeypatch):
    class Cache:
        def search_cities(self, value, *, case_sensitive, contains_search):
            table = {"examplecity": [{"countrycode": "KR", "timezone": "Asia/Seoul"}],
                     "twin": [{"countrycode": "KR", "timezone": "Asia/Seoul"},
                              {"countrycode": "US", "timezone": "America/New_York"}]}
            return table.get(value.casefold(), [])

    aliases = {"south korea": {"KR"}, "united states": {"US"}, "vietnam": {"VN"}}
    monkeypatch.setattr(geography, "datasets", lambda: (aliases, Cache()))


def test_time_zone_from_city_record_and_single_zone_fallback(cities):
    profile = make_profile(contact=dict(city="Examplecity", country="South Korea", location="Examplecity, South Korea"))
    location = derived_facts(profile, today=TODAY)["calc:location"]
    assert location["value"]["tz"] == "Asia/Seoul" and location["value"]["utc_offset"] == "UTC+9"
    assert location["text"] == "city: Examplecity; country: South Korea; time zone: Asia/Seoul (UTC+9)"
    assert not location["unsure"] and location["numbers"] == {"9"}
    # The city filter uses the country; an unknown city falls back to a single-zone country.
    assert derived.time_zone("Twin", "United States") == "America/New_York"
    assert derived.time_zone("Nowhere", "Vietnam") == "Asia/Ho_Chi_Minh"
    unknown = derived_facts(make_profile(contact=dict(city="Nowhere", country="United States")), today=TODAY)["calc:location"]
    assert unknown["unsure"] and unknown["value"]["tz"] == ""


def test_languages_scale_hints_and_test_score_levels():
    profile = make_profile(languages=[dict(name="English", level="C1"),
                                      dict(name="Korean", level="B1", evidence="TOPIK II Level 3")])
    facts = derived_facts(profile, today=TODAY)
    english, korean = facts["calc:language:0"], facts["calc:language:1"]
    assert "Full professional" in english["text"] and "Fluent" in english["text"] and not english["unsure"]
    assert korean["unsure"] and "Professional" not in korean["text"]


def test_links_are_labels_only_and_publications_are_counted():
    profile = make_profile(projects=[dict(id="p1", name="Tool", url="https://example.org/tool")])
    facts = derived_facts(profile, today=TODAY)
    assert facts["calc:link:0"]["text"] == "GitHub profile link"
    assert facts["calc:link:1"]["text"] == "Project Tool link"
    assert all("http" not in item["text"] for item in derived.for_model(facts))
    assert facts["calc:publications"]["numbers"] == {"1"}
