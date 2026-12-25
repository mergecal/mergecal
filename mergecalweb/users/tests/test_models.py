from mergecalweb.users.models import User


def test_user_get_absolute_url(user: User):
    assert user.get_absolute_url() == f"/users/{user.username}/"


def test_full_name_is_the_name_the_user_gave(user: User):
    user.name = "Dana Example"

    assert user.get_full_name() == "Dana Example"


def test_full_name_is_empty_without_a_name(user: User):
    user.name = ""

    assert user.get_full_name() == ""
