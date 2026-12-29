from slug import slug


def test_slug():
    assert slug("  Hello, World! ") == "hello-world"
    assert slug("a--b__c") == "a-b-c"
    assert slug("!!!") == ""
