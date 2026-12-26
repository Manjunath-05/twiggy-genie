"""Safety rules enforced in code. No prompt or model output can switch these off."""


def dish_allergens(dish) -> set[str]:
    found = set(dish.allergens)
    if dish.veg_type == "egg":   # an egg dish counts even if its allergen list omits egg
        found.add("egg")
    return found


def violation(user, dish) -> str | None:
    """Returns why this user must not be served this dish, or None if it is safe."""
    clash = dish_allergens(dish) & set(user.allergens)
    if clash:
        return f"{dish.name} contains {', '.join(sorted(clash))}, which you are allergic to"
    if user.diet == "veg" and dish.veg_type != "veg":
        return f"{dish.name} is not vegetarian"
    if user.diet == "jain" and (dish.veg_type != "veg" or not dish.jain_friendly):
        return f"{dish.name} is not Jain-friendly"
    if user.diet == "eggetarian" and dish.veg_type == "nonveg":
        return f"{dish.name} is non-vegetarian"
    return None
