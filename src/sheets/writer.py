"""Write product rows to a Google Spreadsheet via gspread.

Uses a Google service account JSON key (path provided through the
GOOGLE_APPLICATION_CREDENTIALS env var). The target spreadsheet must be
shared with the service account's email address with edit permission.
"""

from __future__ import annotations

import logging
from typing import Iterable, Sequence

import gspread
from google.oauth2.service_account import Credentials

logger = logging.getLogger(__name__)

_SCOPES = (
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
)


class SheetsWriter:
    def __init__(
        self,
        credentials_path: str,
        spreadsheet_id: str,
        worksheet_name: str,
        columns: Sequence[str],
    ) -> None:
        creds = Credentials.from_service_account_file(credentials_path, scopes=_SCOPES)
        self._client = gspread.authorize(creds)
        self._spreadsheet = self._client.open_by_key(spreadsheet_id)
        self._worksheet = self._get_or_create_worksheet(worksheet_name, len(columns))
        self._columns = list(columns)

    def _get_or_create_worksheet(self, name: str, n_cols: int) -> gspread.Worksheet:
        try:
            return self._spreadsheet.worksheet(name)
        except gspread.WorksheetNotFound:
            logger.info("Creating worksheet %s", name)
            return self._spreadsheet.add_worksheet(title=name, rows=1000, cols=max(n_cols, 10))

    def replace_all(self, rows: Iterable[dict[str, str]]) -> int:
        """Clear the worksheet and rewrite header + every row. Returns the row count."""
        self._worksheet.clear()
        body: list[list[str]] = [list(self._columns)]
        count = 0
        for row in rows:
            body.append([str(row.get(col, "")) for col in self._columns])
            count += 1
        self._worksheet.update(range_name="A1", values=body, value_input_option="RAW")
        logger.info("Wrote %d product rows to spreadsheet", count)
        return count
