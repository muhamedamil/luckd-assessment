"""The one Instagram hashtag searched for each restaurant."""

import unicodedata

from backend.collection.queries import needs_food_qualifier


def restaurant_hashtag(name: str, city_suffix: str) -> str:
    """Return the hashtag for `name`, without the "#".

    The name lowercased with spaces and punctuation removed ("Meghana
    Foods" gives "meghanafoods"). A one-word or common-word name gets
    `city_suffix` too ("Toit" gives "toitbangalore"), since the bare
    word is used for plenty besides the restaurant.
    """
    folded = unicodedata.normalize("NFKC", name).casefold()
    tag = "".join(char for char in folded if char.isalnum())
    return tag + city_suffix if needs_food_qualifier(name) else tag
