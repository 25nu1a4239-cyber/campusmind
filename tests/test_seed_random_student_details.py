from seed_data import random_student_details


def test_random_student_details_are_unique_and_complete():
    profile_1 = random_student_details(1)
    profile_2 = random_student_details(2)

    assert profile_1["name"]
    assert profile_1["parent_name"]
    assert profile_1["parent_mobile"]
    assert profile_1["relationship"]
    assert profile_1["email"]
    assert profile_1["name"] != profile_2["name"]
    assert profile_1["parent_mobile"] != profile_2["parent_mobile"]
