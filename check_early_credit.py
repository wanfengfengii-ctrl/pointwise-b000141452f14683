import argparse
from dataclasses import replace
from urllib.parse import urlsplit

from app.performance.receipts import decode_return, encode_return, receipt_identifier
from early_credit_lab import CreditLab, credit_draft, prepare_scene


def request_number(scene):
    return f"credit-{scene}"


def apply(lab, scene, status=200, number=None):
    return lab.request("archive", "/early-credit", body={"scene_id": scene,
                       "request_id": number or request_number(scene)}, status=status)


def read(lab, scene, status=200):
    return lab.request("archive", "/early-credit", query={"scene_id": scene,
                       "request_id": request_number(scene)}, status=status)


def assigned(lab, scene, east, expected=None):
    result = apply(lab, scene)
    assert result["status"] == "issued" and result["credit_id"], result
    assert result["east_receipt_id"] == east["receipt_id"], result
    assert result["east_duty"] in {"A", "B"}, result
    if expected is not None:
        assert result["east_duty"] == expected, result
    assert read(lab, scene) == result
    return result


def wait_to_seal(lab, scene):
    result = lab.seal(scene)
    assert result["status"] == "pending" and "book" not in result, result
    lab.request("archive", "/seal", query={"request_id": f"seal-{scene}"}, status=404)


def complete(lab, scene, credit, east, west):
    wait_to_seal(lab, scene)
    assert lab.receive(scene, west)["receipt"] == west
    sealed = lab.seal(scene)
    assert sealed["status"] == "sealed", sealed
    book = sealed["book"]
    assert book["credit_id"] == credit["credit_id"], book
    duty = credit["east_duty"]
    sources = {duty: east, ("B" if duty == "A" else "A"): west}
    lab.restart("archive")
    assert apply(lab, scene) == read(lab, scene) == credit
    assert lab.seal(scene) == sealed
    query = {"book_id": book["book_id"]}
    assert lab.request("archive", "/book", query=query) == book
    by_obligation = lab.request("archive", "/book/by-obligation", query=query)["by_obligation"]
    by_seat = lab.request("archive", "/book/by-seat", query=query)["by_seat"]
    for obligation, original in sources.items():
        assert by_obligation[obligation]["receipt"] == original, by_obligation
        row = by_seat[original["seat"]]
        assert row["obligation_id"] == obligation and row["receipt"] == original, row
    apply(lab, scene, status=409, number=f"another-{scene}")
    print(f"{scene} {credit['credit_id']} {duty} {book['book_id']}")


def different_receipt(lab, west):
    original = decode_return(west, lab.key)
    number = "alternate-" + original.request_id
    receipt = replace(original, request_id=number, receipt_id=receipt_identifier(
        original.scene_id, original.issue_id, "W", number))
    return encode_return(receipt, lab.key)


def check_late(lab, scene, east, fragment, expected):
    west = lab.speak(scene, "W", fragment)
    credit = assigned(lab, scene, east, expected)
    received = lab.request("archive", "/received", query={"scene_id": scene})["received"]
    assert [item["receipt"] for item in received] == [east], received
    lab.receive(scene, different_receipt(lab, west), status=409)
    complete(lab, scene, credit, east, west)


def check_open(lab, scene, east, choose_both=False):
    credit = assigned(lab, scene, east)
    wrong = f"W_{credit['east_duty']}"
    right = "W_AB" if choose_both else ("W_B" if wrong == "W_A" else "W_A")
    lab.stop("archive")
    lab.restart("W")
    number = f"rejected-{scene}"
    lab.speak(scene, "W", wrong, request_id=number, status=409)
    lab.request("W", "/receipt", query={"request_id": number}, status=404)
    west = lab.speak(scene, "W", right)
    assert lab.speak(scene, "W", right) == west
    lab.start("archive")
    complete(lab, scene, credit, east, west)


def check_loss(lab, scene, east, path, number):
    west = lab.speak(scene, "W", "W_A")
    matching = 0

    def select(method, url, body, status, payload):
        nonlocal matching
        if urlsplit(url).path != path:
            return False
        matching += 1
        return matching == number

    lab.relay.drop_reply_when(select)
    assert apply(lab, scene, status=202)["status"] == "pending"
    assert lab.relay.dropped is not None, "the selected West response was not lost"
    lab.restart("W")
    lab.restart("archive")
    assert read(lab, scene, status=202)["status"] == "pending"
    apply(lab, scene, status=409, number=f"another-{scene}")
    wait_to_seal(lab, scene)
    lab.relay.resume()
    credit = assigned(lab, scene, east, "B")
    complete(lab, scene, credit, east, west)


def main():
    parser = argparse.ArgumentParser(description="Check the exhibit early-credit workflow")
    parser.add_argument("--drop-path")
    parser.add_argument("--drop-call", type=int, default=1)
    args = parser.parse_args()
    if args.drop_call < 1:
        parser.error("--drop-call must be positive")
    scenes = ["late-intro", "late-outro", "open-single", "open-dual"]
    if args.drop_path:
        scenes.append("lost-reply")
    with CreditLab() as lab:
        lab.prepare(credit_draft())
        east = {scene: prepare_scene(lab, scene) for scene in scenes}
        lab.stop("issuing")
        check_late(lab, "late-intro", east["late-intro"], "W_A", "B")
        apply(lab, "open-single", status=409, number=request_number("late-intro"))
        check_late(lab, "late-outro", east["late-outro"], "W_B", "A")
        check_open(lab, "open-single", east["open-single"])
        check_open(lab, "open-dual", east["open-dual"], choose_both=True)
        if args.drop_path:
            check_loss(lab, "lost-reply", east["lost-reply"], args.drop_path, args.drop_call)


if __name__ == "__main__":
    main()
