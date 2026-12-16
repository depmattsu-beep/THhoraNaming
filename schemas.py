from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Gender = Literal["male", "female", "unisex", "any"]


class BirthInput(BaseModel):
    birth_date: str = Field(..., description="วันเกิดรูปแบบ YYYY-MM-DD หรือ DD/MM/YYYY (รองรับปี พ.ศ.)")
    birth_time: str | None = Field(None, description="เวลาเกิด HH:MM ใช้แยกพุธกลางวัน/กลางคืน")


class ZodiacRequest(BirthInput):
    pass


class GalkiniCheckRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    weekday_id: str = Field(..., description="sunday, monday, ... หรือ wednesday_night")
    strict: bool = Field(False, description="true = ตรวจทุกอักษร, false = ตรวจอักษรแรก")


class CompoundCreateRequest(BaseModel):
    front_word: str = Field(..., min_length=1, max_length=80, description="คำหน้าจากคลังคำบาลี–สันสกฤต")
    back_word: str = Field(..., min_length=1, max_length=80, description="คำหลังจากคลังคำบาลี–สันสกฤต")
    name_type: Literal["first", "surname"] = Field("first", description="first = ชื่อจริง, surname = นามสกุล")
    weekday_id: Literal[
        "sunday",
        "monday",
        "tuesday",
        "wednesday",
        "wednesday_night",
        "thursday",
        "friday",
        "saturday",
    ] | None = Field(None, description="วันเกิด 8 ช่วงวัน (ถ้าต้องการตรวจกาลกิณี)")
    strict_galkini: bool = Field(False, description="true = ตรวจอักษรกาลกิณีทุกตำแหน่ง")
    exclude_names: list[str] = Field(
        default_factory=list,
        max_length=60,
        description="ชื่อที่เคยสร้างแล้วและไม่ต้องการให้ซ้ำ",
    )
    exclude_fronts: list[str] = Field(
        default_factory=list,
        max_length=25,
        description="คำหน้าที่เคยใช้แล้วและไม่ต้องการให้ซ้ำ",
    )

    @field_validator("front_word", "back_word")
    @classmethod
    def clean_word(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("กรุณาเลือกคำจากคลังคำ")
        return cleaned

    @field_validator("exclude_names", "exclude_fronts", mode="before")
    @classmethod
    def clean_exclude_words(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            return []
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            text = str(item or "").strip()
            if text and text not in seen:
                seen.add(text)
                cleaned.append(text)
        return cleaned


class CompoundAICreateRequest(BaseModel):
    prompt: str = Field(
        ...,
        min_length=1,
        max_length=1000,
        description="ประโยคความต้องการแบบอิสระ เช่น อยากได้ชื่อลูกชายเกิดวันพฤหัส ความหมายเกี่ยวกับปัญญา",
    )
    name_type: Literal["first", "surname"] | None = Field(
        None, description="None = ให้ AI ตีความจากข้อความ, first = ชื่อจริง, surname = นามสกุล"
    )
    weekday_id: Literal[
        "sunday",
        "monday",
        "tuesday",
        "wednesday",
        "wednesday_night",
        "thursday",
        "friday",
        "saturday",
    ] | None = Field(None, description="วันเกิด 8 ช่วงวัน (ถ้าต้องการตรวจกาลกิณี)")
    strict_galkini: bool = Field(False, description="true = กรองชื่อที่ชนอักษรกาลกิณีทุกตำแหน่งออก")
    limit: int = Field(6, ge=1, le=12, description="จำนวนชื่อสูงสุดที่ต้องการ")
    exclude_names: list[str] = Field(
        default_factory=list,
        max_length=60,
        description="ชื่อที่เคยแสดงในเซสชันและไม่ต้องการให้ซ้ำ (สูงสุด 60 ชื่อ)",
    )
    exclude_fronts: list[str] = Field(
        default_factory=list,
        max_length=25,
        description="คำหน้าที่เคยแสดงในเซสชันและไม่ต้องการให้ซ้ำ (สูงสุด 25 คำ)",
    )

    @field_validator("prompt")
    @classmethod
    def clean_prompt(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("กรุณาพิมพ์ความต้องการของชื่อที่อยากสร้าง")
        return cleaned

    @field_validator("exclude_names", "exclude_fronts", mode="before")
    @classmethod
    def clean_exclude_words(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            return []
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            text = str(item or "").strip()
            if text and text not in seen:
                seen.add(text)
                cleaned.append(text)
        return cleaned


class RecommendRequest(BaseModel):
    mode: Literal["meaning", "birthday"] = "meaning"
    gender: Gender = "any"
    query: str | None = Field(None, max_length=300, description="ความหมาย/ลักษณะที่ต้องการ")
    birth_date: str | None = None
    birth_time: str | None = None
    zodiac_id: str | None = None
    weekday_id: str | None = None
    limit: int = Field(12, ge=1, le=50)
    offset: int = Field(0, ge=0)
    include_real_names: bool = True
    include_nicknames: bool = True
    filter_galkini: bool = Field(True, description="กรองชื่อที่มีอักษรกาลกิณีออกก่อนจัดอันดับ")
    strict_galkini: bool = Field(False, description="true = ตรวจทุกอักษร, false = ตรวจอักษรแรก")
    include_numerology: bool = False
    weights: dict[str, float] | None = None

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class MeaningRecommendRequest(RecommendRequest):
    mode: Literal["meaning"] = "meaning"


class BirthdayRecommendRequest(RecommendRequest):
    mode: Literal["birthday"] = "birthday"


class NumerologyRequest(BaseModel):
    name: str | None = Field(None, max_length=120, description="ชื่อ (รองรับ alias first_name)")
    first_name: str | None = Field(None, max_length=120, description="ชื่อ (alias ของ name)")
    surname: str | None = Field(None, max_length=120, description="นามสกุล (รองรับ alias last_name)")
    last_name: str | None = Field(None, max_length=120, description="นามสกุล (alias ของ surname)")
    weekday_id: str | None = None
    birth_date: str | None = None
    strict_galkini: bool = False

    @model_validator(mode="after")
    def resolve_names(self) -> "NumerologyRequest":
        first = (self.name if self.name is not None else self.first_name) or ""
        first = first.strip()
        if not first:
            raise ValueError("กรุณาระบุชื่อที่ต้องการตรวจเลขศาสตร์")
        if len(first) > 120:
            raise ValueError("ชื่อต้องยาวไม่เกิน 120 ตัวอักษร")
        self.name = first
        last = (self.surname if self.surname is not None else self.last_name) or ""
        last = last.strip() or None
        if last and len(last) > 120:
            raise ValueError("นามสกุลต้องยาวไม่เกิน 120 ตัวอักษร")
        self.surname = last
        return self


class FavoriteCreate(BaseModel):
    item_type: Literal["real_name", "nickname", "custom"] = "custom"
    item_id: str | None = Field(None, max_length=120)
    name: str = Field(..., min_length=1, max_length=120)
    kind: str | None = None
    meaning: str | None = None
    gender: str | None = None
    zodiac_id: str | None = None
    metadata: dict[str, Any] | None = None
    note: str | None = Field(None, max_length=500)


class FavoriteUpdate(BaseModel):
    note: str | None = Field(None, max_length=500)
    metadata: dict[str, Any] | None = None


class SmartSearchRequest(BaseModel):
    """Natural-language search request for POST /api/ai/smart-search."""

    query: str = Field(..., min_length=1, max_length=1000, description="ประโยคคำค้นภาษาธรรมชาติ")
    gender: Gender | None = Field(None, description="ตัวกรองเพศจากหน้าเว็บ (ถ้ามี) จะทับค่าที่ AI ตีความ")
    name_type: Literal["all", "real", "nickname"] | None = Field(None, description="ประเภทชื่อจากตัวกรองหน้าเว็บ")
    weekday_id: str | None = Field(None, description="วันเกิดจากตัวกรองหน้าเว็บ")
    birth_date: str | None = Field(None, description="วันเกิด YYYY-MM-DD หรือ DD/MM/YYYY (ถ้ามี)")
    birth_time: str | None = Field(None, description="เวลาเกิด HH:MM (ถ้ามี)")
    zodiac_id: str | None = Field(None, description="ราศีจากตัวกรองหน้าเว็บ (ถ้ามี)")
    limit: int = Field(24, ge=1, le=50)
    offset: int = Field(0, ge=0)
    filter_galkini: bool = True
    strict_galkini: bool = False
    include_numerology: bool = True
    exclude_leading_vowel: bool | None = None
    excluded_initials: list[str] | None = None
    traits: list[str] | None = None
    semantic_query: str | None = Field(None, max_length=200)

    @field_validator("query")
    @classmethod
    def clean_query(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("กรุณาพิมพ์ประโยคที่ต้องการค้นหา")
        return cleaned


class NameAnalyzeRequest(BaseModel):
    """Request body for POST /api/ai/analyze-name (feature 2: Name Advisor)."""

    name: str = Field(..., min_length=1, max_length=120, description="ชื่อที่ต้องการวิเคราะห์")
    name_type: Literal["real", "nickname"] | None = Field(
        None, description="ประเภทชื่อ: real หรือ nickname (ไม่บังคับ)"
    )
    birthday: str | None = Field(None, description="วันเกิดรูปแบบ YYYY-MM-DD (ไม่บังคับ)")
    weekday: str | None = Field(
        None, description="รหัสวันเกิดกรณีไม่ได้กรอกวันที่เต็ม เช่น monday, wednesday_night"
    )
    zodiac_id: str | None = Field(None, description="รหัสราศี aries..pisces (ไม่บังคับ)")
    gender: Literal["male", "female", "unisex", "any"] | None = Field(
        None, description="เพศที่ต้องการตรวจความสอดคล้อง (ไม่บังคับ)"
    )

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("กรุณาระบุชื่อที่ต้องการวิเคราะห์")
        return cleaned

    @field_validator("name_type", mode="before")
    @classmethod
    def clean_name_type(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            key = value.strip().lower()
            if not key:
                return None
            if key in {"real", "real_name", "realname"}:
                return "real"
            if key in {"nickname", "nicknames", "nick"}:
                return "nickname"
        return value

    @field_validator("birthday", "weekday", "zodiac_id", mode="before")
    @classmethod
    def clean_optional_text(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("gender", mode="before")
    @classmethod
    def clean_gender(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            key = value.strip().lower()
            return key or None
        return value


class FavoriteCompareItem(BaseModel):
    name: str = Field("", max_length=120)
    name_type: str | None = None

    @field_validator("name", mode="before")
    @classmethod
    def clean_name(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("name_type", mode="before")
    @classmethod
    def clean_item_name_type(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            key = value.strip().lower()
            return key or None
        return value


class FavoriteCompareRequest(BaseModel):
    """Request body for POST /api/ai/compare-favorites (feature 3)."""

    items: list[str | FavoriteCompareItem] = Field(
        ...,
        description="รายการชื่อ 2–5 รายการ (string หรือ object {name, name_type})",
    )
    birthday: str | None = Field(None, description="วันเกิดรูปแบบ YYYY-MM-DD (ไม่บังคับ)")
    weekday: str | None = Field(
        None, description="รหัสวันเกิดกรณีไม่ได้กรอกวันที่เต็ม เช่น monday, wednesday_night"
    )
    zodiac_id: str | None = Field(None, description="รหัสราศี aries..pisces (ไม่บังคับ)")
    gender: Literal["male", "female", "unisex", "any"] | None = Field(
        None, description="เพศที่ต้องการตรวจความสอดคล้อง (ไม่บังคับ)"
    )

    @field_validator("birthday", "weekday", "zodiac_id", mode="before")
    @classmethod
    def clean_optional_text(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("gender", mode="before")
    @classmethod
    def clean_gender(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            key = value.strip().lower()
            return key or None
        return value
