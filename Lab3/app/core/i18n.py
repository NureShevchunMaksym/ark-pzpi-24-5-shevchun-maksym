"""Локалізація: повідомлення двома мовами, місцевий час та одиниці виміру."""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app import models
from app.db.base import utc_now

GRAMS_PER_OUNCE = 28.3495

MESSAGES = {
    "uk": {
        "R-01": "Температура перевищила норму, найвище значення {value}",
        "R-02": "Двері відчинені {value}",
        "R-03": "Вага на полиці «{subject}» змінилася на {value} при закритих дверях",
        "R-04": "Строк придатності минув: {subject}",
        "expired": "Строк придатності минув {date}, перевірте продукт",
        "today": "Використати сьогодні",
        "soon": "Використати протягом 2 днів",
        "week": "Використати протягом тижня",
        "normal": "Звичайний порядок",
        "minutes": "{value} хв",
        "unknown": "невідомо",
        "columns": "Правило;Опис;Початок;Завершення;Джерело",
    },
    "en": {
        "R-01": "Temperature exceeded the limit, highest value {value}",
        "R-02": "Door is open for {value}",
        "R-03": 'Weight on shelf "{subject}" changed by {value} with the door closed',
        "R-04": "Expired: {subject}",
        "expired": "Expired on {date}, check the product",
        "today": "Use today",
        "soon": "Use within 2 days",
        "week": "Use within a week",
        "normal": "Normal order",
        "minutes": "{value} min",
        "unknown": "unknown",
        "columns": "Rule;Description;Started;Ended;Source",
    },
}


@dataclass(frozen=True)
class Localizer:
    """Форматує значення відповідно до налаштувань користувача."""

    locale: str
    timezone: str
    units: str

    @classmethod
    def for_user(cls, user: models.User) -> "Localizer":
        return cls(user.locale, user.timezone, user.units)

    def text(self, key: str, **values) -> str:
        return MESSAGES[self.locale][key].format(**values)

    def today(self, now: datetime | None = None) -> date:
        """Поточна дата в поясі користувача: від неї залежить придатність."""
        return local_date(now or utc_now(), self.timezone)

    def date(self, value: date) -> str:
        if self.locale == "uk":
            return value.strftime("%d.%m.%Y")
        return value.strftime("%m/%d/%Y" if self.units == "imperial" else "%d/%m/%Y")

    def moment(self, value: datetime | None) -> str:
        if value is None:
            return ""
        local = value.astimezone(ZoneInfo(self.timezone))
        return f"{self.date(local.date())} {local:%H:%M}"

    def temperature(self, celsius: float) -> str:
        if self.units == "imperial":
            return self._number(celsius * 9 / 5 + 32, "°F")
        return self._number(celsius, "°C")

    def weight(self, grams: float) -> str:
        if self.units == "imperial":
            return self._number(grams / GRAMS_PER_OUNCE, "oz")
        return self._number(grams, "г" if self.locale == "uk" else "g")

    def minutes(self, value: float) -> str:
        return self.text("minutes", value=f"{value:.0f}")

    def event(self, event: models.StorageEvent) -> str:
        """Текст сповіщення про подію."""
        formats = {
            "R-01": self.temperature,
            "R-02": self.minutes,
            "R-03": self.weight,
        }
        value = self.text("unknown")
        if event.value is not None and event.rule_code in formats:
            value = formats[event.rule_code](float(event.value))
        subject = self.text("unknown")
        if event.batch is not None:
            subject = event.batch.product.name
        elif event.shelf is not None:
            subject = event.shelf.name
        return self.text(event.rule_code, value=value, subject=subject)

    def _number(self, value: float, unit: str) -> str:
        text = f"{value:.1f}"
        return f"{text.replace('.', ',') if self.locale == 'uk' else text} {unit}"


def local_date(moment: datetime, timezone: str) -> date:
    return moment.astimezone(ZoneInfo(timezone)).date()
