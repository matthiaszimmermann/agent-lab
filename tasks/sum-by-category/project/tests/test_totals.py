from totals import totals

HEADER = "category,value"


def test_single_row():
    assert totals([HEADER, "Tools,5"]) == {"Tools": 5}


def test_adds_up_rows_of_a_category():
    assert totals([HEADER, "Tools,5", "Books,1", "Tools,7"]) == {"Tools": 12, "Books": 1}


def test_ignores_spaces_around_the_name():
    assert totals([HEADER, " Tools ,5", "Tools,7"]) == {"Tools": 12}


def test_ignores_upper_and_lower_case():
    assert totals([HEADER, "tools,5", "TOOLS,7", "Books,1"]) == {"Tools": 12, "Books": 1}


def test_no_rows():
    assert totals([HEADER]) == {}
