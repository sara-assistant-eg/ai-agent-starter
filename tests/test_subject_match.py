"""The الأيام case: a similar Wikipedia title must not answer the question.

«مين كتب رواية الأيام؟» once came back with فتحي غانم, because Wikipedia
resolved «الأيام رواية» to «تلك الأيام (رواية)» - a different book. These tests
pin the subject check that catches it, without touching the network.
"""

from agent_starter.tools import _bare_subject, _same_subject


def test_a_similar_title_is_a_different_subject():
    assert _same_subject("الأيام رواية", "تلك الأيام (رواية)") is False


def test_the_real_book_matches():
    assert _same_subject("الأيام", "الأيام (رواية)") is True


def test_a_namesake_person_with_a_qualifier_still_matches():
    assert _same_subject("ماري كوري", "ماري كوري (عالمة)") is True


def test_a_compound_phrase_matches_its_part():
    assert _same_subject("نسبة وتناسب", "تناسب (رياضيات)") is True


def test_exact_titles_match():
    assert _same_subject("ابن خلدون", "ابن خلدون") is True
    assert _same_subject("الإسكندر الأكبر", "الإسكندر الأكبر") is True


def test_bare_subject_drops_the_kind_of_thing():
    assert _bare_subject("الأيام رواية") == "الأيام"
    assert _bare_subject("مين كتب رواية الأيام؟") in ("الأيام", "الأيام؟")


def test_a_full_name_extension_is_the_same_subject():
    assert _same_subject("نابليون", "نابليون بونابرت") is True
    assert _same_subject("مين نابليون؟", "نابليون بونابرت") is True


def test_a_demonstrative_means_a_different_work():
    assert _same_subject("الأيام", "تلك الأيام (رواية)") is False
    assert _same_subject("الأيام رواية", "هذا الأيام") is False
