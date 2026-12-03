import markdown as md
import nh3
from django import template
from django.utils.safestring import mark_safe

register = template.Library()

ALLOWED_TAGS = {"p", "br", "strong", "em", "b", "i", "u", "s", "blockquote", "ul", "ol", "li", "a", "h3", "h4",
                "h5", "hr", "code", "pre", "table", "thead", "tbody", "tr", "th", "td", "sup", "sub"}


@register.filter
def markdown(text):
    if not text:
        return ""
    html = md.markdown(text, extensions=["extra", "sane_lists", "nl2br"])
    return mark_safe(nh3.clean(html, tags=ALLOWED_TAGS, link_rel="noopener noreferrer nofollow"))


@register.filter
def gender_class(person):
    return {"M": "male", "F": "female"}.get(getattr(person, "gender", ""), "unknown")


@register.inclusion_tag("tree/_person_chip.html")
def person_chip(person, note=""):
    return {"p": person, "note": note}


@register.filter
def place_link(place):
    """Место ссылкой на его страницу: «Днепр (Дніпро)», уточнение — во всплывающей подсказке."""
    if not place:
        return ""
    from django.utils.html import format_html
    return format_html('<a href="{}" title="{}">{}</a>', place.get_absolute_url(), place.label, place.display)
