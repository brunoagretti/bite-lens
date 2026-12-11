from collections.abc import Callable
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from bitelens.accounts.models import User
from bitelens.accounts.schemas import AccountView
from bitelens.audit.service import record_write
from bitelens.engine.blocks import Block
from bitelens.engine.difference import Target
from bitelens.errors import DomainError, ErrorCode
from bitelens.plans.models import (
    DayOverride,
    MealSlot,
    Plan,
    PlanVersion,
    SlotTarget,
    TrainingCalendar,
)
from bitelens.plans.schemas import (
    CalendarInput,
    CalendarView,
    DayOverrideInput,
    DayVariantView,
    PlanSource,
    PlanVariants,
    PlanVersionInput,
    PlanVersionView,
    PlanView,
    SlotView,
    TargetInput,
    Variant,
    VariantTargets,
    VersionSummary,
    Weekday,
)

type HasRecords = Callable[[Session, AccountView, date], bool]
type OnVariantChange = Callable[[Session, AccountView, date, Variant, Variant], None]


def no_records(db: Session, account: AccountView, day: date) -> bool:
    """Step 03 supplies an account-scoped meals query in this transaction."""
    return False


def next_effective_date(requested: date | None, today: date, *, has_records: bool) -> date:
    if requested is not None and requested < today:
        raise DomainError(ErrorCode.CONFLICT, "A new version cannot take effect in the past")
    if requested is None or requested == today:
        if has_records:
            if today == date.max:
                raise DomainError(ErrorCode.CONFLICT, "No later effective date is available")
            return today + timedelta(days=1)
        return today
    return requested


def resolve_variant(
    day: date, training_weekdays: list[Weekday], override: Variant | None
) -> Variant:
    if override is not None:
        return override
    return Variant.TRAINING if list(Weekday)[day.weekday()] in training_weekdays else Variant.REST


def lock_account(db: Session, account: AccountView) -> User:
    # Plan activation, profile updates and future meal confirmation share this lock.
    return db.scalars(select(User).where(User.id == account.id).with_for_update()).one()


def _plan(db: Session, account: AccountView, plan_id: UUID | None = None) -> Plan:
    stmt = select(Plan).where(Plan.user_id == account.id)
    if plan_id is not None:
        stmt = stmt.where(Plan.id == plan_id)
    plan = db.scalar(stmt)
    if plan is None:
        raise DomainError(ErrorCode.NOT_FOUND, "Plan not found", plan="not_found")
    return plan


def _versions(db: Session, account: AccountView, plan_id: UUID) -> list[PlanVersion]:
    return list(
        db.scalars(
            select(PlanVersion)
            .where(PlanVersion.user_id == account.id, PlanVersion.plan_id == plan_id)
            .order_by(PlanVersion.effective_from)
        )
    )


def _summary(row: PlanVersion, until: date | None) -> VersionSummary:
    return VersionSummary(
        id=row.id,
        plan_id=row.plan_id,
        effective_from=row.effective_from,
        effective_until=until,
        source=PlanSource(row.source),
    )


def _version_view(
    db: Session, account: AccountView, row: PlanVersion, until: date | None
) -> PlanVersionView:
    slots = list(
        db.scalars(
            select(MealSlot)
            .where(MealSlot.user_id == account.id, MealSlot.version_id == row.id)
            .order_by(MealSlot.position)
        )
    )
    variants = {
        variant: VariantTargets(targets_by_slot={slot.key: dict.fromkeys(Block) for slot in slots})
        for variant in Variant
    }
    targets = db.execute(
        select(SlotTarget, MealSlot.key)
        .join(
            MealSlot, (MealSlot.id == SlotTarget.slot_id) & (MealSlot.user_id == SlotTarget.user_id)
        )
        .where(SlotTarget.user_id == account.id, MealSlot.version_id == row.id)
    )
    for target, key in targets:
        variants[Variant(target.variant)].targets_by_slot[key][Block(target.block)] = TargetInput(
            min=target.min, max=target.max, weight=target.weight
        )
    return PlanVersionView(
        **_summary(row, until).model_dump(),
        instructions=row.instructions,
        timezone=row.timezone,
        meal_slots=[
            SlotView(
                id=slot.id,
                key=slot.key,
                label=slot.label,
                local_time=slot.local_time,
                required=slot.required,
                position=slot.position,
            )
            for slot in slots
        ],
        variants=PlanVariants(training=variants[Variant.TRAINING], rest=variants[Variant.REST]),
    )


def _append(
    db: Session,
    account: AccountView,
    plan: Plan,
    command: PlanVersionInput,
    *,
    timezone: str,
    today: date | None,
    has_records: HasRecords,
    route: str | None,
) -> PlanVersionView:
    local_today = today or datetime.now(ZoneInfo(timezone)).date()
    effective = next_effective_date(
        command.effective_from,
        local_today,
        has_records=(
            (command.effective_from is None or command.effective_from == local_today)
            and has_records(db, account, local_today)
        ),
    )
    latest = db.scalar(
        select(PlanVersion.effective_from)
        .where(PlanVersion.user_id == account.id, PlanVersion.plan_id == plan.id)
        .order_by(PlanVersion.effective_from.desc())
        .limit(1)
    )
    if latest is not None and effective <= latest:
        raise DomainError(
            ErrorCode.CONFLICT,
            "Effective date must be after the latest plan version",
            effective_from=f"Choose a date after {latest.isoformat()}",
        )
    row = PlanVersion(
        user_id=account.id,
        plan_id=plan.id,
        effective_from=effective,
        source=command.source,
        instructions=command.instructions,
        timezone=timezone,
    )
    db.add(row)
    db.flush()
    slots = {
        spec.key: MealSlot(user_id=account.id, version_id=row.id, **spec.model_dump())
        for spec in command.meal_slots
    }
    db.add_all(slots.values())
    db.flush()
    for variant, targets in (
        (Variant.TRAINING, command.variants.training),
        (Variant.REST, command.variants.rest),
    ):
        db.add_all(
            SlotTarget(
                user_id=account.id,
                slot_id=slots[key].id,
                variant=variant,
                block=block,
                min=target.min,
                max=target.max,
                weight=target.weight,
            )
            for key, by_block in targets.targets_by_slot.items()
            for block, target in by_block.items()
            if target is not None
        )
    record_write(db, account.id, route, plan.id, row.id, *(slot.id for slot in slots.values()))
    return _version_view(db, account, row, None)


def create_plan(
    db: Session,
    account: AccountView,
    command: PlanVersionInput,
    *,
    has_records: HasRecords = no_records,
    today: date | None = None,
    route: str | None = None,
) -> PlanVersionView:
    with db.begin():
        user = lock_account(db, account)
        if db.scalar(select(Plan.id).where(Plan.user_id == account.id)) is not None:
            raise DomainError(ErrorCode.CONFLICT, "This account already has a plan")
        plan = Plan(user_id=account.id)
        db.add(plan)
        db.flush()
        return _append(
            db,
            account,
            plan,
            command,
            timezone=user.timezone,
            today=today,
            has_records=has_records,
            route=route,
        )


def append_version(
    db: Session,
    account: AccountView,
    plan_id: UUID,
    command: PlanVersionInput,
    *,
    has_records: HasRecords = no_records,
    today: date | None = None,
    route: str | None = None,
) -> PlanVersionView:
    with db.begin():
        user = lock_account(db, account)
        return _append(
            db,
            account,
            _plan(db, account, plan_id),
            command,
            timezone=user.timezone,
            today=today,
            has_records=has_records,
            route=route,
        )


def list_plans(db: Session, account: AccountView) -> list[PlanView]:
    with db.begin():
        return [
            PlanView(id=plan_id)
            for plan_id in db.scalars(select(Plan.id).where(Plan.user_id == account.id))
        ]


def list_versions(db: Session, account: AccountView, plan_id: UUID) -> list[VersionSummary]:
    with db.begin():
        _plan(db, account, plan_id)
        versions = _versions(db, account, plan_id)
        ends = [row.effective_from for row in versions[1:]] + [None]
        return [_summary(row, end) for row, end in zip(versions, ends, strict=True)]


def get_version(
    db: Session, account: AccountView, plan_id: UUID, version_id: UUID
) -> PlanVersionView:
    with db.begin():
        _plan(db, account, plan_id)
        versions = _versions(db, account, plan_id)
        for i, row in enumerate(versions):
            if row.id == version_id:
                until = versions[i + 1].effective_from if i + 1 < len(versions) else None
                return _version_view(db, account, row, until)
        raise DomainError(ErrorCode.NOT_FOUND, "Plan version not found")


def active_plan(db: Session, account: AccountView, on_date: date | None = None) -> PlanVersionView:
    with db.begin():
        plan = _plan(db, account)
        day = on_date or datetime.now(ZoneInfo(account.profile.timezone)).date()
        versions = _versions(db, account, plan.id)
        for i in reversed(range(len(versions))):
            row = versions[i]
            if row.effective_from <= day:
                until = versions[i + 1].effective_from if i + 1 < len(versions) else None
                return _version_view(db, account, row, until)
        raise DomainError(ErrorCode.NOT_FOUND, "No plan version covers this date", date="no_plan")


def version_on(db: Session, account: AccountView, day: date) -> PlanVersion | None:
    """The plan version effective on a local date, inside the caller's transaction."""
    return db.scalar(
        select(PlanVersion)
        .where(PlanVersion.user_id == account.id, PlanVersion.effective_from <= day)
        .order_by(PlanVersion.effective_from.desc())
        .limit(1)
    )


def version_slots(db: Session, account: AccountView, version_id: UUID) -> list[MealSlot]:
    return list(
        db.scalars(
            select(MealSlot)
            .where(MealSlot.user_id == account.id, MealSlot.version_id == version_id)
            .order_by(MealSlot.position)
        )
    )


def slot_targets(
    db: Session, account: AccountView, slot_id: UUID, variant: Variant
) -> dict[Block, Target | None]:
    """Targets for one slot and variant. Blocks without a row are not prescribed."""
    targets: dict[Block, Target | None] = dict.fromkeys(Block)
    for row in db.scalars(
        select(SlotTarget).where(
            SlotTarget.user_id == account.id,
            SlotTarget.slot_id == slot_id,
            SlotTarget.variant == variant,
        )
    ):
        targets[Block(row.block)] = Target(row.min, row.max, row.weight)
    return targets


def resolve_day_variant(db: Session, account: AccountView, day: date) -> Variant:
    """Calendar and override resolution inside the caller's transaction."""
    override = _override(db, account, day)
    return resolve_variant(
        day, _calendar_days(db, account), Variant(override.variant) if override else None
    )


def _calendar_days(db: Session, account: AccountView) -> list[Weekday]:
    row = db.get(TrainingCalendar, account.id)
    return [Weekday(day) for day in row.training_weekdays] if row else []


def get_calendar(db: Session, account: AccountView) -> CalendarView:
    with db.begin():
        return CalendarView(training_weekdays=_calendar_days(db, account))


def update_calendar(
    db: Session, account: AccountView, command: CalendarInput, *, route: str | None = None
) -> CalendarView:
    with db.begin():
        lock_account(db, account)
        days = [day.value for day in command.training_weekdays]
        row = db.get(TrainingCalendar, account.id)
        if row is None:
            db.add(TrainingCalendar(user_id=account.id, training_weekdays=days))
        else:
            row.training_weekdays = days
        record_write(db, account.id, route, account.id)
        return CalendarView(training_weekdays=command.training_weekdays)


def _override(db: Session, account: AccountView, day: date) -> DayOverride | None:
    return db.scalar(
        select(DayOverride).where(DayOverride.user_id == account.id, DayOverride.local_date == day)
    )


def _day_view(day: date, days: list[Weekday], override: Variant | None) -> DayVariantView:
    return DayVariantView(
        date=day,
        variant=resolve_variant(day, days, override),
        overridden=override is not None,
    )


def get_day_variant(db: Session, account: AccountView, day: date) -> DayVariantView:
    with db.begin():
        override = _override(db, account, day)
        return _day_view(
            day, _calendar_days(db, account), Variant(override.variant) if override else None
        )


def set_day_override(
    db: Session,
    account: AccountView,
    day: date,
    command: DayOverrideInput,
    *,
    on_variant_change: OnVariantChange | None = None,
    route: str | None = None,
) -> DayVariantView:
    with db.begin():
        lock_account(db, account)
        days = _calendar_days(db, account)
        row = _override(db, account, day)
        old = resolve_variant(day, days, Variant(row.variant) if row else None)
        result = _day_view(day, days, command.variant)
        if command.variant is None:
            if row is not None:
                db.delete(row)
        elif row is None:
            row = DayOverride(user_id=account.id, local_date=day, variant=command.variant)
            db.add(row)
        else:
            row.variant = command.variant
        db.flush()
        # The hook runs on every write: a day with records compares against its snapshot,
        # which can differ from the resolved variant after a calendar change.
        if on_variant_change is not None:
            on_variant_change(db, account, day, old, result.variant)
        record_write(db, account.id, route, row.id if row else account.id)
        return result
