from app.imports.parser import apply_similar, merge_items, name_index, parse_and_merge, parse_items, similar_pairs

HOSTS = ("karmayogibharat.atlassian.net",)


def entries(text, **kw):
    return parse_and_merge(text, jira_hosts=HOSTS, **kw)["entries"]


def test_mixed_list_merges_exact_duplicates_only():
    es = entries("Event Hub\nKB-9854\nKB-9854 Event Hub\nhttps://karmayogibharat.atlassian.net/browse/KB-9854\n"
                 "AI Assessment Tools\nAI Assesment Tools")
    hub = next(e for e in es if e["jira_key"] == "KB-9854")
    assert hub["name"] == "Event Hub" and hub["merged_count"] == 3 and hub["lines"] == [1, 2, 3, 4]
    similar = [e for e in es if e["name"] and "Asses" in e["name"]]
    assert len(similar) == 2, "similar names must never be merged automatically"
    assert all(e["status"] == "needs_review" and e["possible_duplicate_of"] for e in similar)


def test_nothing_is_dropped_and_non_features_explain_why():
    es = entries("https://karmayogibharat.atlassian.net/wiki/spaces/K/pages/1\n12345\n"
                 "https://github.com/org/repo\nhttps://karmayogibharat.atlassian.net/jira/software/boards/7")
    assert len(es) == 4 and all(e["status"] == "not_a_feature" and not e["included"] and e["notes"] for e in es)


def test_jira_key_variants():
    es = entries("kb-12640, KB-13434; https://karmayogibharat.atlassian.net/jira/software/c/projects/KB/issues?selectedIssue=KB-77")
    assert sorted(e["jira_key"] for e in es) == ["KB-12640", "KB-13434", "KB-77"]


def test_commas_can_be_kept_inside_names():
    assert len(entries("Reports, analytics and exports", split_commas=False)) == 1
    assert len(entries("Reports, analytics and exports")) == 2


def test_tab_separated_with_header_pairs_name_and_key():
    es = entries("Feature\tJira\nEvent Hub\tKB-9854\nAI Tutor\thttps://karmayogibharat.atlassian.net/browse/KB-1\n"
                 "event hub\tKB-9854")
    assert [(e["name"], e["jira_key"], e["kind"]) for e in es] == [
        ("Event Hub", "KB-9854", "name_and_key"), ("AI Tutor", "KB-1", "name_and_key")]
    assert es[0]["aliases"] == [], "case-only differences are not separate spellings"


def test_csv_with_header():
    es = entries('name,key\n"Reports, exports",KB-5\nAI Tutor,KB-6')
    assert [(e["name"], e["jira_key"]) for e in es] == [("Reports, exports", "KB-5"), ("AI Tutor", "KB-6")]


def test_name_with_two_keys_is_a_conflict_not_a_guess():
    es = entries("Event Hub KB-1\nEvent Hub KB-2\nEvent Hub")
    keyed = [e for e in es if e["jira_key"]]
    assert {e["jira_key"] for e in keyed} == {"KB-1", "KB-2"}
    assert all(e["status"] == "needs_review" for e in es)
    name_only = next(e for e in es if not e["jira_key"])
    assert "different Jira keys" in " ".join(name_only["notes"])


def test_bullets_and_numbering_are_stripped():
    es = entries("1. Event Hub\n- AI Tutor\n• Samuhik Charcha\n[x] Access Control")
    assert [e["name"] for e in es] == ["Event Hub", "AI Tutor", "Samuhik Charcha", "Access Control"]


def test_browse_items_merge_with_pasted_keys():
    r = parse_and_merge("KB-9854", browse_items=[{"key": "KB-9854", "summary": "Event Hub"}], jira_hosts=HOSTS)
    (e,) = r["entries"]
    assert e["name"] == "Event Hub" and e["sources"] == ["browse", "paste"] and r["stats"]["from_browse"] == 1


def test_chunked_similarity_matches_single_pass():
    names = [f"Feature number {i} reporting" for i in range(60)] + ["Event Hub", "Event Hubs"]
    p = parse_items("\n".join(names))
    es = merge_items(p["items"])
    idx = name_index(es)
    whole = sorted(similar_pairs(idx, 0, len(idx)))
    chunked = sorted(similar_pairs(idx, 0, 20) + similar_pairs(idx, 20, 45) + similar_pairs(idx, 45, len(idx)))
    assert whole == chunked and whole
    apply_similar(es, whole)
    assert any(e["name"] == "Event Hubs" for e in [vars(x) for x in es if x.possible_duplicate_of])
