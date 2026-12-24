from http import HTTPStatus

import pytest
from django.test import Client
from django.urls import reverse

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


def test_tag_page_is_titled_after_its_tag(client: Client, post: BlogPost):
    response = client.get(reverse("blog:tag", args=["google-calendar"]))

    assert response.status_code == HTTPStatus.OK
    assert "Google Calendar Guides | MergeCal Blog" in response.content.decode()
    assert list(response.context["blog_posts"]) == [post]


@pytest.mark.django_db
def test_unknown_tag_is_not_found(client: Client):
    response = client.get(reverse("blog:tag", args=["no-such-tag"]))

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_tag_with_only_unpublished_posts_is_not_found(client: Client, post: BlogPost):
    post.published = False
    post.save()

    response = client.get(reverse("blog:tag", args=["google-calendar"]))

    assert response.status_code == HTTPStatus.NOT_FOUND
