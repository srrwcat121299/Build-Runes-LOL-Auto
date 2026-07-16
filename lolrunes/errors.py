class LolRunesError(Exception):
    """Base error for expected CLI failures."""


class ClientUnavailable(LolRunesError):
    """League Client is not running or cannot be reached."""


class RecommendationUnavailable(LolRunesError):
    """No rune recommendation could be resolved for the given query."""
