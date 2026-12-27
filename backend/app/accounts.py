"""One set of tools per TMS key, so a chat's updates always go to the account it came from.

Normally there is one key, ours. The graders' test chats bring their own. Those keys are kept
in memory only, never in the database or logs, so after a restart such a chat must be
started again."""
import logging
import threading
from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

from .agent import Agent
from .config import Settings
from .first_contact import FirstContact
from .tms import TmsClient, TmsWriter

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Account:
    client: TmsClient
    writer: TmsWriter
    agent: Agent
    first_contact: FirstContact


class Accounts:
    def __init__(self, sessions: sessionmaker, reader, settings: Settings, client: TmsClient):
        self._sessions, self._reader, self._settings = sessions, reader, settings
        self.main = self.connect(client)
        self._all = {client.account: self.main}
        self._lock = threading.Lock()

    def connect(self, client: TmsClient) -> Account:
        writer = TmsWriter(client, self._sessions)
        return Account(client, writer,
                       Agent(self._sessions, client, writer, self._reader, self._settings.ops_contact),
                       FirstContact(client, self._sessions))

    def get(self, account: str) -> Account | None:
        return self._all.get(account)

    def add(self, new: Account) -> Account:
        """Two requests may bring the same key at once. They must share one agent, because its
        locks are what keeps messages in order."""
        with self._lock:
            return self._all.setdefault(new.client.account, new)

    def retry_writes(self, stop: threading.Event, every_seconds: float = 60) -> None:
        """Finishes TMS updates that were cut off, also after a restart."""
        while not stop.is_set():
            for account in list(self._all.values()):
                try:
                    account.writer.resume_pending()
                    account.agent.finish_updates()
                except Exception as exc:
                    log.error("Retrying TMS updates failed: %s", type(exc).__name__)
            stop.wait(every_seconds)
