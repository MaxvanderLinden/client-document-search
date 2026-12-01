from client_document_search.main import app


def test_app_title() -> None:
    assert app.title == "Client Document Search"
