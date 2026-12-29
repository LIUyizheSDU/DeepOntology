"""Build configuration: what to scan, what the user wants and which models to call.

One model is enough. ``small`` and ``vision`` fall back to ``default``.
"""

from __future__ import annotations

import shlex
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..credentials import find_key
from ..i18n import Language, t
from ..model import SourceRole

Thinking = Literal["off", "low", "high"]
Role = Literal["default", "small", "vision"]
Task = Literal[
    "transcribe",
    "card",
    "relation",
    "folder",
    "skeleton",
    "entities",
    "extract",
    "table",
    "verify",
    "merge",
    "conflict",
    "origin",
    "compare",
    "tidy",
    "review",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Scan(_Strict):
    """Which files to leave out, in .gitignore syntax."""

    ignore: list[str] = []


class Guide(_Strict):
    """What the user wants from the map, in plain words."""

    #: Whose workspace this is and what they do.
    about: str = Field(default="", max_length=2000)
    #: Subjects to read more closely.
    focus: list[str] = Field(default=[], max_length=20)
    #: Subjects nobody will ask about.
    skip: list[str] = Field(default=[], max_length=20)
    #: House meanings of words, for example {"GMV": "含退款，不含运费"}.
    terms: dict[str, str] = {}


Reading = Literal["auto", "full", "search", "ignore"]
Authority = Literal["official", "draft", "personal", "external", "unknown"]


class FileRule(_Strict):
    """How to treat the files that match a pattern; later rules win field by field."""

    #: .gitignore syntax, one pattern or several.
    match: list[str] = Field(min_length=1)
    #: full reads everything closely, search only indexes, ignore leaves the file out.
    read: Reading = "auto"
    #: Overrides what the model thinks the file is.
    type: SourceRole | None = None
    authority: Authority | None = None
    #: Facts the file does not tell, such as units or what a row stands for.
    note: str = Field(default="", max_length=1000)
    #: False keeps the content away from the model service during a build.
    send: bool = True

    @field_validator("match", mode="before")
    @classmethod
    def _one_or_many(cls, value: object) -> object:
        return [value] if isinstance(value, str) else value

    @field_validator("match")
    @classmethod
    def _positive(cls, value: list[str]) -> list[str]:
        for pattern in value:
            if not pattern.strip() or pattern.lstrip().startswith(("!", "#")):
                raise ValueError(f"unusable pattern {pattern!r}; list files that should match")
        return value


class CommandOperator(_Strict):
    """A command that turns files of one format into a format that is supported."""

    name: str = Field(pattern=r"^[\w-]{1,60}$")
    #: .gitignore syntax, one pattern or several.
    match: list[str] = Field(min_length=1)
    #: Program and arguments, with {input}, {output} or {outdir}. No shell is involved.
    command: list[str] = Field(min_length=1)
    #: Extension of the result, such as ".docx".
    output: str
    #: Seconds per file.
    timeout: float = Field(default=120, gt=0)
    #: Change it to read all files again, for instance after an update of the program.
    version: str = ""

    @field_validator("match", mode="before")
    @classmethod
    def _one_or_many(cls, value: object) -> object:
        return [value] if isinstance(value, str) else value

    @field_validator("command", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        return shlex.split(value) if isinstance(value, str) else value

    @field_validator("output")
    @classmethod
    def _known(cls, value: str) -> str:
        from .operators import CONVERTED

        value = "." + value.strip().casefold().lstrip(".")
        if value not in CONVERTED:
            raise ValueError(f"cannot read {value}; use one of {' '.join(sorted(CONVERTED))}")
        return value

    @model_validator(mode="after")
    def _uses_the_file(self) -> CommandOperator:
        text = " ".join(self.command)
        if "{input}" not in text or not ("{output}" in text or "{outdir}" in text):
            raise ValueError("command needs {input}, and {output} or {outdir}")
        return self


class Model(_Strict):
    """An OpenAI-compatible chat endpoint."""

    base_url: str
    model: str
    #: Name of the key, in the environment or saved by ``auth set``; never the key itself.
    api_key_env: str = "DEEPSEEK_API_KEY"
    vision: bool = False
    #: Most parallel requests; the build slows down by itself when refused.
    concurrency: int = Field(default=16, ge=1)
    max_output_tokens: int = Field(default=32000, ge=256)
    #: Seconds without any data after which a request is repeated.
    timeout: float = Field(default=60, gt=0)
    #: How to switch thinking: DeepSeek's request fields, or do not send any.
    thinking_style: Literal["deepseek", "none"] = "deepseek"

    def key(self) -> str:
        """Read the API key from the environment or the user's saved keys."""
        value = find_key(self.api_key_env)
        if not value:
            raise ConfigError(
                t(
                    "没有密钥 {0}：运行 deepontology auth set {0}，或设置同名的环境变量",
                    self.api_key_env,
                )
            )
        return value


class TaskSetting(_Strict):
    """Model role and thinking effort for one task."""

    model: Role = "default"
    thinking: Thinking = "off"


class Limits(_Strict):
    """How much work the model may do in one build."""

    #: Source text given to deep extraction, in estimated tokens.
    extract_tokens: int = Field(default=3_000_000, ge=0)
    #: Share of that one file may take before all other files had their turn.
    file_share: float = Field(default=0.1, gt=0, le=1)
    #: The most one file may take at all; its best passages are read, the rest stays searchable.
    file_tokens: int = Field(default=40_000, ge=0)
    #: The same for reports and other files that set no rules.
    report_tokens: int = Field(default=12_000, ge=0)
    #: Table structures explained by the model.
    tables: int = Field(default=600, ge=0)
    #: Images and scanned pages transcribed, in total and per file.
    vision_pages: int = Field(default=2000, ge=0)
    vision_pages_per_file: int = Field(default=40, ge=0)
    #: Groups of similar statements, and pairs of documents, checked for contradictions.
    conflicts: int = Field(default=2000, ge=0)
    document_pairs: int = Field(default=1000, ge=0)
    #: Share of the extraction budget spent on passages selection left out.
    audit_share: float = Field(default=0.03, ge=0, le=0.5)


class ConfigError(ValueError):
    """Raised for unusable configuration."""


TASK_DEFAULTS: dict[Task, TaskSetting] = {
    "transcribe": TaskSetting(model="vision", thinking="off"),
    "card": TaskSetting(model="small", thinking="off"),
    "relation": TaskSetting(model="small", thinking="low"),
    "folder": TaskSetting(model="small", thinking="off"),
    "skeleton": TaskSetting(model="default", thinking="low"),
    "entities": TaskSetting(model="default", thinking="low"),
    "extract": TaskSetting(model="default", thinking="low"),
    "table": TaskSetting(model="default", thinking="low"),
    "verify": TaskSetting(model="small", thinking="low"),
    "merge": TaskSetting(model="small", thinking="low"),
    "conflict": TaskSetting(model="default", thinking="high"),
    "origin": TaskSetting(model="small", thinking="off"),
    "compare": TaskSetting(model="default", thinking="low"),
    "tidy": TaskSetting(model="small", thinking="low"),
    "review": TaskSetting(model="default", thinking="high"),
}


class Config(_Strict):
    """The whole configuration file."""

    #: Language of names, statements and answers; the files decide if it is not set.
    language: Language | None = None
    scan: Scan = Scan()
    guide: Guide = Guide()
    files: list[FileRule] = []
    operators: list[CommandOperator] = []
    models: dict[Role, Model] = {}
    tasks: dict[Task, TaskSetting] = {}
    limits: Limits = Limits()

    @model_validator(mode="after")
    def _has_default(self) -> Config:
        if self.models and "default" not in self.models:
            raise ValueError("models.default is required when models are configured")
        if "vision" in self.models and not self.models["vision"].vision:
            raise ValueError("models.vision must set vision = true")
        return self

    @classmethod
    def load(cls, path: Path | None) -> Config:
        """Read a TOML file, or return defaults without a file."""
        if path is None:
            return cls()
        return cls.model_validate(tomllib.loads(path.read_text(encoding="utf-8")))

    def setting(self, task: Task) -> TaskSetting:
        """Return the setting of a task; unset fields keep the task defaults."""
        base = TASK_DEFAULTS[task]
        own = self.tasks.get(task)
        return base.model_copy(update=own.model_dump(exclude_unset=True)) if own else base

    def role(self, task: Task) -> Role:
        """Return the configured role that serves a task, after fallback."""
        role = self.setting(task).model
        return role if role in self.models else "default"

    def model(self, task: Task) -> Model:
        """Return the endpoint for a task."""
        if not self.models:
            raise ConfigError(t("没有配置模型，请在配置文件中填写 [models.default]"))
        chosen = self.models[self.role(task)]
        if task == "transcribe" and not chosen.vision:
            raise ConfigError(t("没有可用的视觉模型，扫描页会标为未解析"))
        return chosen
