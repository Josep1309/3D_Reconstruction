import numpy as np
import cv2

def generar_patrones_binarios(
    width,
    height,
    periodo=18,
    num_pasos=3,
    orientacion='vertical'
):
    """
    Genera patrones de franjas binarias (onda cuadrada 50% duty cycle)
    desplazados uniformemente para fringe shifting.

    Parámetros:
    - width, height: Resolución del proyector en píxeles.
    - periodo: Ancho total de una franja blanco+negro en píxeles (P = 18).
    - num_pasos: Cantidad de capturas de corrimiento (típicamente 3 o 4).
    - orientacion: 'vertical' (franjas en columnas) o 'horizontal' (en filas).
    """
    patrones = []
    
    # Desplazamiento por cada paso
    desplazamiento_por_paso = periodo / num_pasos

    for i in range(num_pasos):
        shift = i * desplazamiento_por_paso

        if orientacion == 'vertical':
            # Coordenadas X repetidas verticalmente
            x = np.arange(width)
            # Función cuadrada periódica binaria (0 o 255)
            # Ciclo de trabajo (duty cycle) al 50%: periodo/2
            fila = ((x + shift) % periodo < (periodo / 2.0)).astype(np.uint8) * 255
            patron = np.tile(fila, (height, 1))

        elif orientacion == 'horizontal':
            # Coordenadas Y repetidas horizontalmente
            y = np.arange(height)
            columna = ((y + shift) % periodo < (periodo / 2.0)).astype(np.uint8) * 255
            patron = np.tile(columna[:, np.newaxis], (1, width))

        else:
            raise ValueError("Orientación debe ser 'vertical' o 'horizontal'")

        patrones.append(patron)

    return patrones

def generar_patrones_sinusoidales(width, height, periodo=18, num_pasos=18, orientacion="vertical", gamma=1.0):
    """Franjas sinusoidales de 8 bits, en fase con la fundamental de `generar_patrones_binarios`.

    La onda cuadrada es blanca donde (x + n) mod P < P/2: su centro (y el máximo de su fundamental)
    está en c = (ceil(P/2) - 1) / 2. La sinusoide I = (1 + cos(2*pi*(x + n - c)/P)) / 2 tiene el
    máximo en el mismo lugar, así que `fase.py` la decodifica sin cambios. Con `gamma` != 1 se
    proyecta 255·I^(1/gamma) para que el proyector, con esa gamma, muestre I.
    """
    if orientacion not in ("vertical", "horizontal"):
        raise ValueError("Orientación debe ser 'vertical' o 'horizontal'")
    centro = (np.ceil(periodo / 2.0) - 1.0) / 2.0
    largo = width if orientacion == "vertical" else height
    t = np.arange(largo, dtype=np.float64)
    patrones = []
    for i in range(num_pasos):
        shift = i * periodo / num_pasos
        intensidad = 0.5 * (1.0 + np.cos(2.0 * np.pi * (t + shift - centro) / periodo))
        perfil = np.round(255.0 * intensidad ** (1.0 / gamma)).astype(np.uint8)
        patrones.append(np.tile(perfil, (height, 1)) if orientacion == "vertical"
                        else np.tile(perfil[:, np.newaxis], (1, width)))
    return patrones


# --- Generación y guardado ---
if __name__ == "__main__":
    from pathlib import Path

    PERIODO = 18        # Paso de 18 píxeles
    NUM_PASOS = 6       # 6-step phase shifting (desplazamiento de 3 px por paso)
    ANCHO = 912         # Resolución del LightCrafter 4500 (ancho x alto = 912 x 1140)
    ALTO = 1140
    destino = Path(__file__).resolve().parent.parent / "recursos" / "patterns"  # ejemplo de prueba
    destino.mkdir(parents=True, exist_ok=True)

    imagenes = generar_patrones_binarios(
        width=ANCHO, 
        height=ALTO, 
        periodo=PERIODO, 
        num_pasos=NUM_PASOS, 
        orientacion='vertical'
    )

    for idx, img in enumerate(imagenes):
        nombre_archivo = str(destino / f"patron_binario_paso_{idx+1}_de_{NUM_PASOS}.png")
        cv2.imwrite(nombre_archivo, img)
        print(f"Guardado: {nombre_archivo} (shift = {idx * (PERIODO / NUM_PASOS):.1f} px)")