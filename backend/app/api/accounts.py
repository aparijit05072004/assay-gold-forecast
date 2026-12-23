"""Authentication and price-alert endpoints."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import PriceAlert, User
from ..schemas import AlertIn, AlertOut, LoginIn, PrefsIn, RegisterIn, TokenOut, UserOut
from ..security import create_token, current_user, enforce_limit, hash_password, rate_limit, verify_password
from ..services.ticker import ticker

router = APIRouter(tags=["accounts"])
MAX_ACTIVE_ALERTS = 25
EMAIL_TAKEN = "An account with this email already exists. Sign in instead."


@router.post("/auth/register", response_model=TokenOut, status_code=201,
             dependencies=[Depends(rate_limit("auth", 10, 60))])
def register(body: RegisterIn, db: Session = Depends(get_db)) -> TokenOut:
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_TAKEN)
    user = User(email=email, password_hash=hash_password(body.password), display_name=body.display_name)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # a simultaneous sign-up won the race
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, EMAIL_TAKEN) from None
    return TokenOut(access_token=create_token(user.id), user=UserOut.model_validate(user))


@router.post("/auth/login", response_model=TokenOut, dependencies=[Depends(rate_limit("auth", 10, 60))])
def login(body: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    email = body.email.lower()
    enforce_limit(f"login-account:{email}", 20, 900)  # slows guessing spread over many addresses
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email or password is incorrect.")
    return TokenOut(access_token=create_token(user.id), user=UserOut.model_validate(user))


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.patch("/auth/me", response_model=UserOut)
def update_me(body: PrefsIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(user, k, v)
    db.merge(user)
    db.commit()
    return user


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[PriceAlert]:
    return db.scalars(select(PriceAlert).where(PriceAlert.user_id == user.id)
                      .order_by(PriceAlert.created_at.desc())).all()


def _check_alert(db: Session, user: User, symbol: str, condition: str, target: float) -> None:
    """Rules an alert must meet whenever it becomes active, whether new or re-armed."""
    active = db.scalar(select(func.count()).select_from(PriceAlert)
                       .where(PriceAlert.user_id == user.id, PriceAlert.status == "ACTIVE"))
    if active >= MAX_ACTIVE_ALERTS:
        raise HTTPException(422, f"You can keep up to {MAX_ACTIVE_ALERTS} active alerts. Delete one to add another.")
    snap = ticker.snapshot()
    if not snap:
        return
    current = snap["xauusd"] if symbol == "XAUUSD" else snap["inr_per_10g"][symbol[3:]]
    if not (current * 0.3 <= target <= current * 3):
        raise HTTPException(422, f"Target must be within 30%–300% of the current price ({current:,.2f}).")
    if (condition == "ABOVE" and current >= target) or (condition == "BELOW" and current <= target):
        raise HTTPException(422, "The price is already past this target, so the alert would fire immediately.")


@router.post("/alerts", response_model=AlertOut, status_code=201,
             dependencies=[Depends(rate_limit("alerts", 20, 60))])
def create_alert(body: AlertIn, user: User = Depends(current_user), db: Session = Depends(get_db)) -> PriceAlert:
    _check_alert(db, user, body.symbol, body.condition, body.target_value)
    alert = PriceAlert(user_id=user.id, symbol=body.symbol, unit="oz" if body.symbol == "XAUUSD" else "10g",
                       condition=body.condition, target_value=body.target_value, note=body.note)
    db.add(alert)
    db.commit()
    ticker.refresh_alerts()
    return alert


@router.delete("/alerts/{alert_id}", status_code=204)
def delete_alert(alert_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    alert = db.get(PriceAlert, alert_id)
    if not alert or alert.user_id != user.id:
        raise HTTPException(404, "Alert not found.")
    db.delete(alert)
    db.commit()
    ticker.refresh_alerts()


@router.post("/alerts/{alert_id}/rearm", response_model=AlertOut)
def rearm_alert(alert_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)) -> PriceAlert:
    alert = db.get(PriceAlert, alert_id)
    if not alert or alert.user_id != user.id:
        raise HTTPException(404, "Alert not found.")
    if alert.status == "ACTIVE":
        return alert
    _check_alert(db, user, alert.symbol, alert.condition, alert.target_value)
    alert.status, alert.triggered_at, alert.triggered_price = "ACTIVE", None, None
    alert.created_at = datetime.now(timezone.utc)
    db.commit()
    ticker.refresh_alerts()
    return alert
