from uuid import UUID


class ClientNotFoundError(Exception):
    def __init__(self, client_id: UUID) -> None:
        super().__init__(f"Client {client_id} not found")
        self.client_id = client_id


class DuplicateEmailError(Exception):
    def __init__(self, email: str) -> None:
        super().__init__(f"A client with email {email} already exists")
        self.email = email
