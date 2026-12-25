from mergecalweb.users.models import User


def test_user_get_absolute_url(user: User):
    assert user.get_absolute_url() == f"/users/{user.username}/"


def test_full_name_is_the_name_the_user_gave():
    assert User(name="Dana Levi").get_full_name() == "Dana Levi"
    assert User(name="").get_full_name() == ""
