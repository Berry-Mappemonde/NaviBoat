"""Association-approved facts, independent of the partner's planning geometry."""

BERRY_ID = "voyage-berry-mappemonde"
PLANNED_STOPOVERS = 17
APPROXIMATE_DISTANCE_NM = 39_300
PLANNING_ROUTE = "illustrative planning route"
EXPEDITION_SUMMARY = (
    f"The Berry-Mappemonde expedition plans {PLANNED_STOPOVERS} stopovers over approximately "
    f"{APPROXIMATE_DISTANCE_NM:,} nautical miles. No vessel has been acquired yet. "
    "The expedition will depart after a vessel is acquired. No date has been set. "
    "Crew berths and cabins are priced on request."
)
EXPEDITION_DESCRIPTION = (
    f"{EXPEDITION_SUMMARY} NAVIGUIDE · {PLANNING_ROUTE}. Availability is unconfirmed."
)


def is_seed_description(description: str | None) -> bool:
    """Identify the two original templates without touching edited or publisher copy."""
    return description is not None and description.startswith(
        (
            "Crew berth on the Berry-Mappemonde expedition aboard",
            "Cabin on the Berry-Mappemonde stage",
        )
    )
