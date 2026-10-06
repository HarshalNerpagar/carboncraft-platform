"""Identity-preserving normalization for references returned by DTDC."""


def same_carrier_reference(actual, expected):
    """Accept DTDC's casing/whitespace normalization, but no identity changes.

    Booking echoes the submitted lowercase UUID customer reference. Tracking
    later returns the same reference uppercased. Every non-presentation
    character must remain identical so a reused docket still fails closed.
    """
    return (str(actual or '').strip().casefold()
            == str(expected or '').strip().casefold())
