import requests

import app as app_module
from app.services import email_delivery_service


def _application(tmp_path):
    return app_module.create_app({
        "APP_ENV": "testing",
        "TESTING": True,
        "SECRET_KEY": "email-delivery-test-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'email-delivery.sqlite').as_posix()}",
        "MAIL_SUPPRESS_SEND": False,
        "MAIL_DEFAULT_SENDER": "Agri Direct <mail@example.test>",
        "MAILJET_API_KEY": "test-mailjet-public-key",
        "MAILJET_API_SECRET": "test-mailjet-private-key",
    })


def test_send_email_uses_mailjet_https_api_with_bounded_timeout(tmp_path, monkeypatch):
    calls = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"Messages": [{"Status": "success"}]}

    def fake_post(url, **kwargs):
        calls["url"] = url
        calls.update(kwargs)
        return Response()

    monkeypatch.setattr(email_delivery_service.requests, "post", fake_post)
    application = _application(tmp_path)

    with application.app_context():
        assert email_delivery_service.send_email(
            ["farmer@example.test"],
            "Verify your Agri-Direct email",
            "Your verification code is 123456.",
        )

    assert calls["url"] == "https://api.mailjet.com/v3.1/send"
    assert calls["auth"] == (
        "test-mailjet-public-key",
        "test-mailjet-private-key",
    )
    assert calls["json"] == {
        "Messages": [{
            "From": {
                "Email": "mail@example.test",
                "Name": "Agri Direct",
            },
            "To": [{"Email": "farmer@example.test"}],
            "Subject": "Verify your Agri-Direct email",
            "TextPart": "Your verification code is 123456.",
        }],
    }
    assert calls["timeout"] == (3.05, 8)


def test_send_email_returns_false_if_mailjet_request_fails(tmp_path, monkeypatch):
    def fail_request(*_args, **_kwargs):
        raise requests.Timeout()

    monkeypatch.setattr(email_delivery_service.requests, "post", fail_request)
    application = _application(tmp_path)

    with application.app_context():
        assert not email_delivery_service.send_email(
            ["farmer@example.test"],
            "Verify your Agri-Direct email",
            "Your verification code is 123456.",
        )


def test_send_email_fails_if_mailjet_rejects_a_recipient(tmp_path, monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"Messages": [{"Status": "error"}]}

    monkeypatch.setattr(
        email_delivery_service.requests,
        "post",
        lambda *_args, **_kwargs: Response(),
    )
    application = _application(tmp_path)

    with application.app_context():
        assert not email_delivery_service.send_email(
            ["farmer@example.test"],
            "Verify your Agri-Direct email",
            "Your verification code is 123456.",
        )
