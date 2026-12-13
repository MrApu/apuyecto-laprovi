from dataclasses import dataclass

LOCAL_RESTAURANTE = "restaurante"

LOCALES_NOMBRES = {
    LOCAL_RESTAURANTE: "LA PROVINCIAL RESTAURANTE",
}
LOCAL_NAMES = LOCALES_NOMBRES

@dataclass
class Local:
    id: str = "restaurante"
    nombre: str = "LA PROVINCIAL RESTAURANTE"
    activo: bool = True

    @property
    def display_name(self) -> str:
        return self.nombre
