"""POST /account/delete: delete the account of the session, after its password."""

from fastapi import APIRouter, Request

from app.ask_notes.delete_account import StaffAccount, WrongPassword, delete_account
from app.ask_notes.ingest_document import FileNotDeleted
from app.core import rate_limits
from app.core.auth_router import ClientAddress, CurrentUser, DeleteAccountRequest, NoEchoRoute, password_tries, refusal

router = APIRouter(prefix="/account", route_class=NoEchoRoute, tags=["account"])


@router.post("/delete", status_code=204)
def delete_account_endpoint(body: DeleteAccountRequest, request: Request, user: CurrentUser, address: ClientAddress) -> None:
    counted = rate_limits.count(*password_tries(user.email or "", address))  # the same limits as at log in
    wrong = False
    try:
        delete_account(user.id, body.password)
    except WrongPassword as error:
        wrong = True
        raise refusal(403, "wrong_password", "The password is wrong. Nothing was deleted.") from error
    except StaffAccount as error:
        message = "A clinic account can't delete itself, because the record of who saw which patient would go. Ask the owner."
        raise refusal(403, "staff_account", message) from error
    except FileNotDeleted as error:
        message = "Your account was not deleted, because a PDF file could not be removed. Try again."
        raise refusal(503, "file_not_deleted", message) from error
    finally:
        if not wrong:
            rate_limits.give_back(counted)
    request.app.state.drop_chats(user.id)  # the chats in memory, with their waiting saves (app/api.py)
