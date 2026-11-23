"""Ops Board pure helpers: Telegram initData HMAC, ops JWT isolation, scan parsing, photo sniffing, signed file URLs,
transition fields. No DB, no network. Fake data only."""
import hashlib
import hmac
import io
import json
import time
from decimal import Decimal
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from app.services.ops import board, stages
from app.services.ops.stages import OrderFacts, StageState

BOT_TOKEN = "123456789:TEST-fake-token-for-unit-tests-only-xx"
NOW = 1_795_000_000


def make_init_data(token: str = BOT_TOKEN, *, user_id: int = 900001, auth_date: int = NOW, extra: dict | None = None,
                   tamper: bool = False) -> str:
    fields = {"auth_date": str(auth_date), "query_id": "AAHfake",
              "user": json.dumps({"id": user_id, "first_name": "Test", "username": "tester"}, separators=(",", ":")),
              **(extra or {})}
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    if tamper:
        fields["user"] = fields["user"].replace(str(user_id), str(user_id + 1))
    return urlencode(fields)


# ---------------------------------------------------------------- initData
def test_init_data_valid():
    init = board.validate_init_data(make_init_data(extra={"start_param": "o_CC-2611-0042", "chat_type": "supergroup"}),
                                    BOT_TOKEN, now=NOW + 60)
    assert init.user_id == 900001
    assert init.start_param == "o_CC-2611-0042"
    assert init.chat_type == "supergroup"


def test_init_data_matches_reference_algorithm():
    fields = {"auth_date": "1700000000", "user": '{"id":1}', "query_id": "q"}
    dcs = "auth_date=1700000000\nquery_id=q\nuser={\"id\":1}"
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    assert board.init_data_hash(fields, BOT_TOKEN) == hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()


def test_init_data_signature_field_is_part_of_the_check_string():
    raw = make_init_data(extra={"signature": "abc"})
    assert board.validate_init_data(raw, BOT_TOKEN, now=NOW).user_id == 900001


@pytest.mark.parametrize("age,code", [(24 * 3600 + 1, "expired"), (-301, "expired")])
def test_init_data_expired_or_future(age, code):
    with pytest.raises(board.InitDataError) as e:
        board.validate_init_data(make_init_data(), BOT_TOKEN, now=NOW + age)
    assert e.value.code == code


def test_init_data_tampered():
    with pytest.raises(board.InitDataError) as e:
        board.validate_init_data(make_init_data(tamper=True), BOT_TOKEN, now=NOW)
    assert e.value.code == "bad_hash"


def test_init_data_wrong_bot_token():
    with pytest.raises(board.InitDataError) as e:
        board.validate_init_data(make_init_data(token="999:other-bot-token-xxxxxxxxxxxxxxxxxxxx"), BOT_TOKEN, now=NOW)
    assert e.value.code == "bad_hash"


@pytest.mark.parametrize("raw,code", [
    ("", "malformed"), ("hash=zz", "bad_hash"), ("a=1&a=2&hash=" + "0" * 64, "malformed"), ("x" * 9000, "malformed"),
])
def test_init_data_malformed(raw, code):
    with pytest.raises(board.InitDataError) as e:
        board.validate_init_data(raw, BOT_TOKEN, now=NOW)
    assert e.value.code == code


def test_init_data_needs_token_and_user():
    with pytest.raises(board.InitDataError) as e:
        board.validate_init_data(make_init_data(), "", now=NOW)
    assert e.value.code == "not_configured"
    fields = {"auth_date": str(NOW), "chat_instance": "1"}
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    with pytest.raises(board.InitDataError) as e:
        board.validate_init_data(urlencode(fields), BOT_TOKEN, now=NOW)
    assert e.value.code == "no_user"


# ---------------------------------------------------------------- JWT isolation
class _Staff:
    id = uuid4()
    roles = ["production"]


def test_ops_token_roundtrip_and_isolation_from_admin_tokens():
    from app.services.auth_service import auth_service
    token, exp = board.issue_token(_Staff(), "telegram")
    claims = board.decode_token(token)
    assert claims and claims["sub"] == str(_Staff.id) and claims["scope"] == "ops" and claims["aud"] == "ops-board"
    assert auth_service.verify_token(token) is None            # never usable on admin routes
    admin = auth_service.create_access_token(uuid4(), "a@invalid.test", "admin")
    assert board.decode_token(admin) is None                   # admin JWT is not an ops token
    assert board.decode_token(token[:-2] + "xx") is None


def test_ops_token_expired():
    from datetime import datetime, timedelta, timezone
    token, _ = board.issue_token(_Staff(), "link", now=datetime.now(timezone.utc) - timedelta(hours=13))
    assert board.decode_token(token) is None


# ---------------------------------------------------------------- links and scan parsing
def test_board_urls(monkeypatch):
    monkeypatch.delenv(board.BOARD_URL_ENV, raising=False)
    assert board.board_url() == "https://dashboard.carboncraft.in/ops"
    assert board.board_url("cc-2611-0042") == "https://dashboard.carboncraft.in/ops/o/CC-2611-0042"
    assert board.start_param("CC-2611-0042") == "o_CC-2611-0042"
    assert len(board.start_param("X" * 100)) <= 64


@pytest.mark.parametrize("text,code", [
    ("CC-2611-0042", "CC-2611-0042"), ("cc 2611 42", "CC-2611-0042"),
    ("https://dashboard.carboncraft.in/ops/o/CC-2611-0042", "CC-2611-0042"),
    ("https://t.me/mira_carboncraft_bot/board?startapp=o_CC-2611-0042", "CC-2611-0042"),
    ("Job slip CC-2611-0042 black", "CC-2611-0042"), ("1234567890123", None), ("hello", None),
])
def test_extract_order_code(text, code):
    assert board.extract_order_code(text) == code


# ---------------------------------------------------------------- photos
def _jpeg() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (120, 120, 120)).save(buf, "JPEG")
    return buf.getvalue()


def test_photo_checks():
    assert board.check_photo(_jpeg(), "image/jpeg") == "image/jpeg"
    assert board.check_photo(b"\x89PNG\r\n\x1a\n" + b"0" * 20, "application/octet-stream") == "image/png"
    with pytest.raises(board.PhotoRejected) as e:
        board.check_photo(b"%PDF-1.7 fake", "image/jpeg")          # lies about its type
    assert e.value.code == "bad_type" and e.value.status == 415
    with pytest.raises(board.PhotoRejected) as e:
        board.check_photo(b"\xff\xd8\xff" + b"0" * board.MAX_PHOTO_BYTES, "image/jpeg")
    assert e.value.code == "too_large" and e.value.status == 413
    with pytest.raises(board.PhotoRejected):
        board.check_photo(b"", "image/jpeg")


def test_signed_file_urls():
    fid = uuid4()
    url = board.signed_file_url(fid, now=NOW)
    q = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))
    assert board.verify_file_signature(fid, int(q["exp"]), q["sig"], False, now=NOW)
    assert not board.verify_file_signature(fid, int(q["exp"]), q["sig"], True, now=NOW)       # thumb ≠ original
    assert not board.verify_file_signature(uuid4(), int(q["exp"]), q["sig"], False, now=NOW)
    assert not board.verify_file_signature(fid, int(q["exp"]), q["sig"], False, now=int(q["exp"]) + 1)
    assert board.signed_file_url(fid, now=NOW) == board.signed_file_url(fid, now=NOW + 5)      # stable for caching


# ---------------------------------------------------------------- transitions → board buttons
F = OrderFacts(order_number="CC-2611-0042", amount=Decimal(3599), advance_paid=Decimal(2000), payment_status="advance_paid",
               card_details_submitted=True)


def test_transition_fields_and_preview():
    hold = board.transition_view(stages.get("hold"), StageState("in_production"), F)
    assert hold["fields"][0]["name"] == "reason" and hold["fields"][0]["required"]
    assert hold["danger"] and hold["emoji"] == "⏸️" and hold["text"] == "Hold"
    made = board.transition_view(stages.get("made"), StageState("in_production"), F)
    assert made["fields"] == [] and made["to_stage"] == "awaiting_balance" and made["primary"]
    shipped_known = board.transition_fields(stages.get("shipped"), StageState("packed", flags={"awb": "AWB123"}), F)
    assert shipped_known == []
    assert board.transition_fields(stages.get("shipped"), StageState("packed"), F)[0]["name"] == "awb"
    cod = board.transition_fields(stages.get("cod_ok"), StageState("awaiting_balance"), F)
    assert cod[0]["default"] == 1599.0


def test_transitions_for_respects_roles():
    class S:
        def __init__(self, roles):
            self.roles, self.active, self.id = roles, True, uuid4()
    prod = board.Principal(staff=S(["production"]), via="telegram")
    viewer = board.Principal(staff=board.ViewerStaff(display_name="Admin"), via="admin")
    names = [t["name"] for t in board.transitions_for(prod, StageState("in_production"), F)]
    assert names[0] == "made" and "problem" in names and "hold" not in names
    assert board.transitions_for(viewer, StageState("in_production"), F) == []


def test_stage_meta_covers_every_stage():
    meta = board.stage_meta()
    assert [m["key"] for m in meta] == list(stages.ALL_STAGES)
    assert all(m["title"] and m["phase"] for m in meta)
