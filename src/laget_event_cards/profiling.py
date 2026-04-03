from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
import time


@dataclass
class RunProfiler:
    phase_durations: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    counters: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    started_at: float = field(default_factory=time.perf_counter)

    @contextmanager
    def phase(self, name: str):
        started = time.perf_counter()
        try:
            yield
        finally:
            self.phase_durations[name] += time.perf_counter() - started

    def increment(self, name: str, amount: int = 1) -> None:
        self.counters[name] += amount

    def render(self) -> str:
        total = time.perf_counter() - self.started_at
        lines = ["Profiling:"]
        for phase_name, duration in sorted(self.phase_durations.items(), key=lambda item: item[0]):
            details = format_counter_details(phase_name, self.counters)
            suffix = f" ({details})" if details else ""
            lines.append(f"- {phase_name}: {duration:.1f}s{suffix}")
        lines.append(f"- total: {total:.1f}s")
        return "\n".join(lines) + "\n"


def format_counter_details(phase_name: str, counters: dict[str, int]) -> str:
    prefixes = (
        phase_name,
        phase_name.replace(" ", "_"),
    )
    parts: list[str] = []
    for key in sorted(counters):
        if any(key.startswith(prefix + ".") for prefix in prefixes):
            label = key.split(".", 1)[1]
            parts.append(f"{counters[key]} {label}")
    return ", ".join(parts)
