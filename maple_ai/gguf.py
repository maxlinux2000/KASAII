"""Lector mínimo de cabeceras GGUF: arquitectura, metadatos y tipos de tensores.

Sirve para comprobar que un modelo descargado es realmente ternario
(TQ1_0 / TQ2_0 / Q2_0, los tipos ternarios que entiende llama.cpp oficial).
Q2_0 (tipo 42) llegó a llama.cpp oficial en 2026: lo usan Nemotron y Bonsai ternarios.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

GGML_TYPES = {
    0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 6: "Q5_0", 7: "Q5_1", 8: "Q8_0", 9: "Q8_1",
    10: "Q2_K", 11: "Q3_K", 12: "Q4_K", 13: "Q5_K", 14: "Q6_K", 15: "Q8_K",
    16: "IQ2_XXS", 17: "IQ2_XS", 18: "IQ3_XXS", 19: "IQ1_S", 20: "IQ4_NL", 21: "IQ3_S",
    22: "IQ2_S", 23: "IQ4_XS", 24: "I8", 25: "I16", 26: "I32", 27: "I64", 28: "F64",
    29: "IQ1_M", 30: "BF16", 34: "TQ1_0", 35: "TQ2_0", 39: "MXFP4", 40: "NVFP4", 41: "Q1_0", 42: "Q2_0",
    43: "F8_E4M3",
}
TERNARY_TYPES = {34, 35, 42}
TERNARY_NAMES = ("TQ1_0", "TQ2_0", "Q2_0")

_FIXED = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?",
          10: "<Q", 11: "<q", 12: "<d"}


class GGUFError(ValueError):
    pass


@dataclass
class GGUFInfo:
    version: int
    metadata: dict[str, Any]
    n_tensors: int
    # tipo → [nº tensores, nº parámetros]
    types: dict[str, list[int]] = field(default_factory=dict)
    unknown_types: set[int] = field(default_factory=set)

    @property
    def arch(self) -> str:
        return str(self.metadata.get("general.architecture", "?"))

    @property
    def name(self) -> str:
        return str(self.metadata.get("general.name", ""))

    @property
    def total_params(self) -> int:
        return sum(v[1] for v in self.types.values())

    @property
    def ternary_params(self) -> int:
        return sum(v[1] for k, v in self.types.items() if k in TERNARY_NAMES)

    @property
    def is_ternary(self) -> bool:
        return self.ternary_params > 0

    @property
    def ternary_fraction(self) -> float:
        t = self.total_params
        return self.ternary_params / t if t else 0.0

    def summary(self) -> str:
        lines = [f"Arquitectura: {self.arch}" + (f"   Nombre: {self.name}" if self.name else ""),
                 f"GGUF v{self.version}, {self.n_tensors} tensores, {self.total_params / 1e9:.2f} B parámetros"]
        parts = sorted(self.types.items(), key=lambda kv: -kv[1][1])
        lines.append("Tipos: " + ", ".join(f"{k} {v[1] / max(1, self.total_params):.0%}" for k, v in parts))
        if self.is_ternary:
            kinds = "/".join(k for k in TERNARY_NAMES if k in self.types)
            lines.append(f"✅ Ternario: {self.ternary_fraction:.0%} de los pesos en {kinds}")
            if "Q2_0" in self.types:
                lines.append("ℹ️  Q2_0 necesita llama.cpp b11556 o posterior (las versiones anteriores dan respuestas sin sentido).")
        else:
            lines.append("⚠️  No contiene tensores ternarios TQ1_0/TQ2_0/Q2_0")
        if self.unknown_types:
            lines.append(f"⚠️  Tipos desconocidos para llama.cpp oficial: {sorted(self.unknown_types)} "
                         "(p. ej. I2_S de BitNet.cpp); probablemente necesite otro motor.")
        return "\n".join(lines)


class _Reader:
    def __init__(self, f: BinaryIO):
        self.f = f

    def read(self, n: int) -> bytes:
        b = self.f.read(n)
        if len(b) != n:
            raise GGUFError("fichero GGUF truncado")
        return b

    def unpack(self, fmt: str):
        return struct.unpack(fmt, self.read(struct.calcsize(fmt)))[0]

    def u32(self) -> int:
        return self.unpack("<I")

    def u64(self) -> int:
        return self.unpack("<Q")

    def string(self) -> str:
        n = self.u64()
        if n > 1 << 26:
            raise GGUFError("cadena demasiado larga (¿fichero corrupto?)")
        return self.read(n).decode("utf-8", "replace")

    def skip(self, n: int) -> None:
        self.f.seek(n, 1)

    def value(self, t: int) -> Any:
        if t in _FIXED:
            return self.unpack(_FIXED[t])
        if t == 8:
            return self.string()
        if t == 9:
            it, n = self.u32(), self.u64()
            if it in _FIXED:
                self.skip(n * struct.calcsize(_FIXED[it]))
            elif it == 8:
                for _ in range(n):
                    self.skip(self.u64())
            else:
                raise GGUFError(f"array de tipo {it} no soportado")
            return f"<array de {n}>"
        raise GGUFError(f"tipo de metadato desconocido {t}")


def is_gguf(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"GGUF"
    except OSError:
        return False


def read_info(path: Path) -> GGUFInfo:
    with open(path, "rb") as f:
        r = _Reader(f)
        if r.read(4) != b"GGUF":
            raise GGUFError("no es un fichero GGUF (cabecera incorrecta)")
        version = r.u32()
        if version not in (2, 3):
            raise GGUFError(f"versión GGUF no soportada: {version}")
        n_tensors, n_kv = r.u64(), r.u64()
        meta: dict[str, Any] = {}
        for _ in range(n_kv):
            key = r.string()
            meta[key] = r.value(r.u32())
        info = GGUFInfo(version=version, metadata=meta, n_tensors=n_tensors)
        for _ in range(n_tensors):
            r.skip(r.u64())  # nombre
            nd = r.u32()
            n = 1
            for _ in range(nd):
                n *= r.u64()
            t = r.u32()
            r.skip(8)  # offset
            name = GGML_TYPES.get(t)
            if name is None:
                info.unknown_types.add(t)
                name = f"tipo{t}"
            slot = info.types.setdefault(name, [0, 0])
            slot[0] += 1
            slot[1] += n
        return info
