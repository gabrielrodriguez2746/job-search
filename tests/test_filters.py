from pipeline.filters import dedupe, in_scope, job_key, location_ok


def test_job_key_ignores_case_punctuation_and_brackets():
    assert job_key("Acme", "Senior Android Engineer (m/f/d)") == job_key("ACME", "senior android engineer")
    assert job_key("Acme", "Senior Android Engineer") != job_key("Other", "Senior Android Engineer")


def test_in_scope_keeps_android_and_mobile_titles(android):
    assert in_scope("Senior Android Engineer", "", android)
    assert in_scope("Staff Mobile Engineer", "", android)


def test_in_scope_drops_junior_and_cross_platform_titles(android):
    assert not in_scope("Junior Android Developer", "Kotlin", android)
    assert not in_scope("Senior Flutter Developer", "Android", android)
    assert not in_scope("Senior React Native Engineer", "Android", android)


def test_in_scope_drops_ios_backend_and_qa_titles(android):
    assert not in_scope("Senior iOS Mobile Engineer", "Swift", android)
    assert not in_scope("Senior Backend Engineer (Python/Kotlin)", "Kotlin", android)
    assert not in_scope("Mobile QA Engineer", "Android", android)
    assert in_scope("Senior Mobile Engineer (Native iOS and Android)", "", android)
    assert in_scope("Senior Android Engineer (Contractor)", "", android)  # self-employed roles are in scope


def test_in_scope_drops_unrelated_titles(android):
    assert not in_scope("Senior Data Analyst", "Android", android)
    assert not in_scope("Senior Product Manager, Mobile", "Android", android)
    assert not in_scope("Lead Product Designer — Mobile Casual Games", "", android)
    assert not in_scope("Kotlin Coding Specialist - AI Trainer", "Kotlin", android)


def test_generic_titles_need_android_in_description(android):
    assert in_scope("Senior Software Engineer", "You will build our Android app in Kotlin", android)
    assert not in_scope("Senior Software Engineer", "Go and Postgres microservices", android)
    assert not in_scope("Software Engineer | Java, Kotlin, Microservicios", "Spring Boot and Kotlin services", android)
    assert not in_scope("Platform Engineer", "Kubernetes and Terraform", android)


def test_dedupe_keeps_longest_description_and_skips_seen():
    jobs = [
        {"company": "Acme", "title": "Senior Android Engineer", "description": "short", "site": "indeed"},
        {"company": "acme", "title": "Senior Android Engineer", "description": "a much longer text", "site": "linkedin"},
        {"company": "Beta", "title": "Senior Mobile Engineer", "description": "x"},
    ]
    result = dedupe(jobs, seen={job_key("Beta", "Senior Mobile Engineer")})
    assert len(result) == 1
    assert result[0]["site"] == "linkedin"
    assert result[0]["key"] == job_key("Acme", "Senior Android Engineer")


def test_location_ok_keeps_barcelona_and_country_only(android):
    assert location_ok("Barcelona, Catalonia, Spain", False, "", "", android)
    assert location_ok("Sant Cugat del Vallès, Catalonia, Spain", False, "", "", android)
    assert location_ok("Spain", False, "", "", android)


def test_location_ok_keeps_other_cities_only_when_remote_is_mentioned(android):
    assert not location_ok("Berlin, Berlin, Germany", False, "Senior Android Engineer", "Office in Mitte", android)
    assert location_ok("Berlin, Berlin, Germany", False, "Senior Android Engineer", "Fully remote within the EU", android)
    assert location_ok("Paris, France", False, "Lead Mobile Engineer - Remote", "", android)
    assert location_ok("Madrid, Spain", True, "", "", android)
