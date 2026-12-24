from http import HTTPStatus

import pytest
from django.test import Client

from .models import BlogPost


@pytest.fixture
def post(db) -> BlogPost:
    post = BlogPost.objects.create(
        title="Merge two calendars",
        text="<p>Steps</p>",
        published=True,
    )
    post.tags.add("Google Calendar")
    return post


def test_post_names_its_own_address_as_canonical(client: Client, post: BlogPost):
    response = client.get(post.get_absolute_url() + "?utm_source=newsletter")

    address = f"https://mergecal.org{post.get_absolute_url()}"
    content = response.content.decode()
    assert f'<link rel="canonical" href="{address}" />' in content
    assert f'<meta property="og:url" content="{address}" />' in content


def test_post_address_with_trailing_slash_redirects(client: Client, post: BlogPost):
    response = client.get(post.get_absolute_url() + "/?utm_source=news")

    assert response.status_code == HTTPStatus.MOVED_PERMANENTLY
    assert response.url == post.get_absolute_url() + "?utm_source=news"
