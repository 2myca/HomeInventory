"""Minimal local physical-confirmation view, not a general history API."""


def confirmation_summary(event):
    if event is None:
        return None
    if event["kind"] != "physical_confirm" or event["subjectType"] != "container":
        raise RuntimeError("Expected a container confirmation event")
    return {
        "locationId": event["details"]["locationId"],
        "version": event["details"]["version"],
        "recordedAt": event["occurredAt"],
    }


def confirmation_result(result):
    return {"container": result["container"],
            "confirmation": confirmation_summary(result["activity"])}
