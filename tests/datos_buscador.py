"""Catalogo y consultas representativas para el Buscador Comercial.

Los nombres y codigos de ``PRODUCTOS_REPRESENTATIVOS`` se tomaron de los
catalogos reales de ``catalogos_de_prueba/`` (3JGT, FFMJ, La Fuente, LGM,
Tamboterca y GAC) y se normalizaron para que cada ficha sea legible. El
objetivo es medir relevancia y latencia con vocabulario de ferreteria, no con
nombres inventados de laboratorio.

El modulo no importa la aplicacion ni se conecta a la base: solo entrega datos
deterministas que usan las pruebas de relevancia y el medidor de rendimiento.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

# Casos que debe cubrir la bateria de consultas. Sirven para comprobar que la
# muestra no se quede solo en coincidencias exactas.
CASOS_RELEVANCIA = (
    "exacta",
    "parcial",
    "codigo",
    "mayusculas",
    "acento",
    "sinonimo_morfologico",
    "sinonimo_semantico",
    "sin_resultados",
)


@dataclass(frozen=True)
class ProductoPrueba:
    """Ficha minima de un producto del catalogo de prueba."""

    codigo: str
    nombre: str
    marca: str
    categoria: str
    proveedor: str
    precio: Decimal
    descripcion: str = ""
    presentacion: str = ""
    stock: int = 0


@dataclass(frozen=True)
class ConsultaCalidad:
    """Consulta con el resultado que se considera correcto para la medicion."""

    consulta: str
    caso: str
    esperados: tuple[str, ...]
    limite: int = 10
    nota: str = ""

    def acerto(self, codigos: list[str]) -> bool:
        """Indica si alguno de los codigos esperados aparece en el resultado."""
        return any(codigo in codigos for codigo in self.esperados)


# ---------------------------------------------------------------------------
# Catalogo base: 60 fichas reales de ferreteria.
# ---------------------------------------------------------------------------

PRODUCTOS_REPRESENTATIVOS: tuple[ProductoPrueba, ...] = (
    # Riego y plomeria
    ProductoPrueba(
        "M110150",
        'MANGUERA RIEGO 150 PSI 3" (90MM) ROLLO 100 MTRS',
        "3JGT",
        "Riego",
        "3JGT Conexiones de Riego",
        Decimal("245.24"),
        "Manguera para riego agricola y jardin de alta presion",
        'Rollo de 100 metros',
    ),
    ProductoPrueba(
        "MAN-808",
        'MANGUERA ALTA PRESION 1/2" 12MM 300PSI ROLLO',
        "LGM",
        "Riego",
        "LGM Import",
        Decimal("280.13"),
        "Manguera flexible para agua y riego",
        "Rollo",
    ),
    ProductoPrueba(
        "MC5008",
        'MANGUERA PVC CRISTAL 90 PSI 1" NIVEL 50 METROS',
        "LGM",
        "Riego",
        "LGM Import",
        Decimal("136.36"),
        "Manguera transparente para nivel y conduccion de agua",
        "Rollo de 50 metros",
    ),
    ProductoPrueba(
        "ABR-108",
        'ABRAZADERA PARA MANGUERA 3/8" DIAMETRO 1/2"',
        "LGM",
        "Riego",
        "LGM Import",
        Decimal("8.49"),
        "Abrazadera metalica para sujetar mangueras",
        "Unidad",
    ),
    ProductoPrueba(
        "B3212",
        'ASPERSORES 3"',
        "3JGT",
        "Riego",
        "3JGT Conexiones de Riego",
        Decimal("2.00"),
        "Aspersor plastico para riego de jardin",
        "Unidad",
    ),
    ProductoPrueba(
        "G0800000002",
        'ASPERSOR PLASTICO 3/4"',
        "FFMJ",
        "Riego",
        "FFMJ Ferreteria",
        Decimal("2.85"),
        "Aspersor para manguera de riego",
        "Unidad",
    ),
    ProductoPrueba(
        "A0300000407",
        'CODO A.F 1" X 90',
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("0.65"),
        "Codo de hierro galvanizado para agua fria",
        "Unidad",
    ),
    ProductoPrueba(
        "A0300000639",
        'ANILLO PVC 3/4" X 1/2" C/ROSCA',
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("0.45"),
        "Anillo reductor de PVC con rosca",
        "Unidad",
    ),
    ProductoPrueba(
        "A0500000005",
        'LLAVE DE JARDIN 1/2" ACERO INOXIDABLE',
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("4.59"),
        "Llave de paso para jardin y manguera",
        "Unidad",
    ),
    ProductoPrueba(
        "F-1628",
        'TUBO EXTENSION PLASTICO 1-1/2PGD X 4',
        "LF",
        "Plomeria",
        "La Fuente",
        Decimal("0.30"),
        "Tubo de extension para desague",
        "Unidad",
    ),
    ProductoPrueba(
        "A0500000001",
        'GRIFO PARA FILTRO CON TUERCA Y GOMA',
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("0.90"),
        "Grifo para filtro de agua",
        "Unidad",
    ),
    ProductoPrueba(
        "A0300000155",
        'VALVULA CHECK 1" BRONCE T/COMPUERTA',
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("11.39"),
        "Valvula de retencion de bronce para agua",
        "Unidad",
    ),
    ProductoPrueba(
        "L0100000067",
        'TEFLON 1/2" X 10MTS',
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("0.25"),
        "Cinta de teflon para sellar roscas",
        "Unidad",
    ),
    ProductoPrueba(
        "A0400000073",
        'SIFON CORRUGADO 1-1/4"',
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("1.78"),
        "Sifon flexible para lavamanos",
        "Unidad",
    ),
    ProductoPrueba(
        "PE-0025",
        "PEGA TANKE 1000",
        "FFMJ",
        "Plomeria",
        "FFMJ Ferreteria",
        Decimal("1.99"),
        "Pegamento para tanques y tuberia de agua",
        "Unidad",
    ),
    # Electricidad
    ProductoPrueba(
        "EL-0036",
        "CABLE SPT 2 X 12 100% COBRE DE 100 MTS",
        "FFMJ",
        "Electricidad",
        "FFMJ Ferreteria",
        Decimal("128.80"),
        "Cable electrico de cobre para instalacion",
        "Rollo de 100 metros",
    ),
    ProductoPrueba(
        "KS-78004",
        "BOMBILLO LED 12W E27 6500K LUZ BLANCA",
        "LGM",
        "Electricidad",
        "LGM Import",
        Decimal("1.69"),
        "Bombillo LED de bajo consumo para uso domestico",
        "Unidad",
    ),
    ProductoPrueba(
        "ADB3-63-2PC20",
        "BREAKER TERMOMAGNETICO 2P 20AMP 400V",
        "LGM",
        "Electricidad",
        "LGM Import",
        Decimal("4.97"),
        "Interruptor automatico para tablero electrico",
        "Unidad",
    ),
    ProductoPrueba(
        "INT-11",
        "INTERRUPTOR TRIPLE 120V 15A PLASTICO BEIGE",
        "LGM",
        "Electricidad",
        "LGM Import",
        Decimal("1.28"),
        "Interruptor de pared de tres vias",
        "Unidad",
    ),
    ProductoPrueba(
        "TOM-001",
        "TOMACORRIENTE DOBLE 120V 15A BLANCO",
        "GAC",
        "Electricidad",
        "GAC Distribuidor",
        Decimal("2.40"),
        "Tomacorriente de pared con dos salidas",
        "Unidad",
    ),
    ProductoPrueba(
        "ENC-002",
        "ENCHUFE 2P+T 15A BLANCO",
        "GAC",
        "Electricidad",
        "GAC Distribuidor",
        Decimal("1.60"),
        "Enchufe macho con toma de tierra",
        "Unidad",
    ),
    ProductoPrueba(
        "CIN-003",
        'CINTA AISLANTE VINILICA 3/4" X 20MTS',
        "LF",
        "Electricidad",
        "La Fuente",
        Decimal("1.15"),
        "Cinta aislante para empalmes electricos",
        "Unidad",
    ),
    ProductoPrueba(
        "EXT-004",
        "EXTENSION ELECTRICA 3 TOMAS 3 MTS",
        "LF",
        "Electricidad",
        "La Fuente",
        Decimal("6.75"),
        "Extension electrica con tres tomacorrientes",
        "Unidad",
    ),
    # Construccion
    ProductoPrueba(
        "E0600000030",
        'CLAVO DE ACERO RANURADO 2" (50MM) X 1 KG',
        "FFMJ",
        "Construccion",
        "FFMJ Ferreteria",
        Decimal("4.54"),
        "Clavo de acero para madera y construccion",
        "Bolsa de 1 kg",
    ),
    ProductoPrueba(
        "SOL-0001",
        "ALAMBRE DULCE ROLLO DE 750 GR BOBINA 20 UNIDADES",
        "FFMJ",
        "Construccion",
        "FFMJ Ferreteria",
        Decimal("2.60"),
        "Alambre dulce para amarre de cabilla",
        "Bobina",
    ),
    ProductoPrueba(
        "CEM-001",
        "CEMENTO GRIS PORTLAND 42.5 KG",
        "GAC",
        "Construccion",
        "GAC Distribuidor",
        Decimal("7.90"),
        "Cemento gris para concreto y pega de bloque",
        "Saco de 42.5 kg",
    ),
    ProductoPrueba(
        "CAB-002",
        'CABILLA CORRUGADA 3/8" X 6 MTS',
        "GAC",
        "Construccion",
        "GAC Distribuidor",
        Decimal("4.20"),
        "Cabilla de acero corrugada para concreto armado",
        "Unidad de 6 metros",
    ),
    ProductoPrueba(
        "MAL-003",
        'MALLA GALVANIZADA 1" X 30 MTS',
        "LF",
        "Construccion",
        "La Fuente",
        Decimal("34.06"),
        "Malla metalica galvanizada para cerramiento",
        "Rollo de 30 metros",
    ),
    ProductoPrueba(
        "BLQ-004",
        "BLOQUE DE CONCRETO 15 X 20 X 40 CM",
        "GAC",
        "Construccion",
        "GAC Distribuidor",
        Decimal("0.95"),
        "Bloque de concreto para pared",
        "Unidad",
    ),
    ProductoPrueba(
        "CAL-005",
        "CAL HIDRATADA 20 KG",
        "GAC",
        "Construccion",
        "GAC Distribuidor",
        Decimal("3.60"),
        "Cal hidratada para mezcla y pintura",
        "Saco de 20 kg",
    ),
    ProductoPrueba(
        "TUB-006",
        "TUBO DE HIERRO RECTANGULAR 2 X 1 X 1.5MM",
        "GAC",
        "Construccion",
        "GAC Distribuidor",
        Decimal("2.00"),
        "Tubo estructural de hierro para soldadura",
        "Unidad",
    ),
    ProductoPrueba(
        "E0800000002",
        "BISAGRA CAZOLETA CURVA C/FRENO [PAR]",
        "FFMJ",
        "Construccion",
        "FFMJ Ferreteria",
        Decimal("1.78"),
        "Bisagra de cazoleta para puerta de mueble",
        "Par",
    ),
    ProductoPrueba(
        "F0300000373",
        'NIVEL TORPEDO 9"',
        "FFMJ",
        "Construccion",
        "FFMJ Ferreteria",
        Decimal("1.55"),
        "Nivel de burbuja para trabajos de albanileria",
        "Unidad",
    ),
    # Herramientas
    ProductoPrueba(
        "PN202422",
        "TALADRO ROTATIVO 3/8 500W EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("44.30"),
        "Taladro electrico para concreto y madera",
        "Unidad",
    ),
    ProductoPrueba(
        "F0100000086",
        'CEPILLO DE ALAMBRE P/TALADRO 25MM X 1/4"',
        "FFMJ",
        "Herramientas",
        "FFMJ Ferreteria",
        Decimal("1.50"),
        "Cepillo de alambre para taladro",
        "Unidad",
    ),
    ProductoPrueba(
        "ESM-650W",
        'ESMERIL ANGULAR 4-1/2" 650W',
        "GAC",
        "Herramientas",
        "GAC Distribuidor",
        Decimal("92.00"),
        "Esmeril angular para corte y desbaste de metal",
        "Unidad",
    ),
    ProductoPrueba(
        "22-003",
        "MARTILLO CABO DE MADERA 16OZ EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("4.99"),
        "Martillo de carpintero con cabo de madera",
        "Unidad",
    ),
    ProductoPrueba(
        "F0300000012",
        "DESTORNILLADOR 6X150 PALA",
        "FFMJ",
        "Herramientas",
        "FFMJ Ferreteria",
        Decimal("1.38"),
        "Destornillador de pala para tornillos",
        "Unidad",
    ),
    ProductoPrueba(
        "51-062",
        "JUEGO DE DESTORNILLADORES 7 PZAS EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("8.44"),
        "Juego de destornilladores de precision",
        "Juego de 7 piezas",
    ),
    ProductoPrueba(
        "55-330",
        "BROCA ESCALONADA HSS 4-32MM EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("6.97"),
        "Broca escalonada para taladro",
        "Unidad",
    ),
    ProductoPrueba(
        "F0100000061",
        'DISCO DE CORTE 14" NAJUSHAYU',
        "FFMJ",
        "Herramientas",
        "FFMJ Ferreteria",
        Decimal("4.20"),
        "Disco de corte para metal",
        "Unidad",
    ),
    ProductoPrueba(
        "03-099",
        "CINTA METRICA 3M (16MM) CON FORRO EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("2.52"),
        "Cinta metrica retractil",
        "Unidad",
    ),
    ProductoPrueba(
        "JUE-205",
        "JUEGO DE LLAVES 9 PZAS TORX",
        "LGM",
        "Herramientas",
        "LGM Import",
        Decimal("3.84"),
        "Juego de llaves torx",
        "Juego de 9 piezas",
    ),
    ProductoPrueba(
        "23-012",
        "SEGUETA P/SIERRAS CALADORAS 5PZAS EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("2.05"),
        "Segueta para sierra caladora",
        "Juego de 5 piezas",
    ),
    ProductoPrueba(
        "16-043",
        "HACHA 3.5 LIBRAS C/CABO FIBRA EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("16.49"),
        "Hacha para leña con cabo de fibra",
        "Unidad",
    ),
    ProductoPrueba(
        "17-046",
        "ESCUADRA PARA CARPINTERO 150MM EXXEL",
        "EXXEL",
        "Herramientas",
        "La Fuente",
        Decimal("1.61"),
        "Escuadra de carpintero",
        "Unidad",
    ),
    ProductoPrueba(
        "F0300000133",
        'LIMA REDONDA 7/32" P/CADENA MOTOSIERRA',
        "FFMJ",
        "Herramientas",
        "FFMJ Ferreteria",
        Decimal("1.06"),
        "Lima redonda para afilar cadena de motosierra",
        "Unidad",
    ),
    # Pintura
    ProductoPrueba(
        "PIN-946",
        "PINTURA ALUMINIO GALON 3.78 LTS",
        "GAC",
        "Pintura",
        "GAC Distribuidor",
        Decimal("7.00"),
        "Pintura de aluminio para proteccion de metales",
        "Galon",
    ),
    ProductoPrueba(
        "11-001",
        'BROCHA CERDA MANGO PLASTICO 1" EXXEL',
        "EXXEL",
        "Pintura",
        "La Fuente",
        Decimal("0.59"),
        "Brocha de cerda para pintura",
        "Unidad",
    ),
    ProductoPrueba(
        "11-009",
        'CAMISA P/RODILLO CORTO 6MM 9" EXXEL',
        "EXXEL",
        "Pintura",
        "La Fuente",
        Decimal("1.29"),
        "Camisa de repuesto para rodillo de pintura",
        "Unidad",
    ),
    ProductoPrueba(
        "F0100000017",
        "LIJA DE AGUA 150",
        "FFMJ",
        "Pintura",
        "FFMJ Ferreteria",
        Decimal("0.30"),
        "Lija de agua para lijado de superficie",
        "Unidad",
    ),
    ProductoPrueba(
        "TH00000001",
        "THINNER ACRILICO PROVEQUIM 1 GALON",
        "PROVEQUIM",
        "Pintura",
        "FFMJ Ferreteria",
        Decimal("12.76"),
        "Thinner para diluir pintura acrilica",
        "Galon",
    ),
    ProductoPrueba(
        "30-103",
        "PISTOLA B/SILICON EXXEL DELGADA 15W",
        "EXXEL",
        "Pintura",
        "La Fuente",
        Decimal("4.70"),
        "Pistola para silicon caliente",
        "Unidad",
    ),
    ProductoPrueba(
        "RT-5502-20W",
        "PISTOLA DE SILICON 20W BARRA DELGADA",
        "LGM",
        "Pintura",
        "LGM Import",
        Decimal("4.33"),
        "Pistola de silicon de 20 vatios",
        "Unidad",
    ),
    # Seguridad industrial
    ProductoPrueba(
        "F0200000011",
        "GUANTE DE TELA CON PUNTOS DE GOMA",
        "FFMJ",
        "Seguridad industrial",
        "FFMJ Ferreteria",
        Decimal("0.52"),
        "Guante de trabajo con puntos antideslizantes",
        "Par",
    ),
    ProductoPrueba(
        "F0200000002",
        "LENTES DE SEGURIDAD TRANSPARENTE CUADRADO",
        "FFMJ",
        "Seguridad industrial",
        "FFMJ Ferreteria",
        Decimal("1.13"),
        "Lentes de proteccion para trabajo",
        "Unidad",
    ),
    ProductoPrueba(
        "40-205",
        "LENTE DE SEGURIDAD TRANSPARENTE EXXEL",
        "EXXEL",
        "Seguridad industrial",
        "La Fuente",
        Decimal("1.30"),
        "Lente de seguridad transparente",
        "Unidad",
    ),
    ProductoPrueba(
        "LEN-102",
        "LENTES PARA SOLDAR COLOR AMARILLO",
        "LGM",
        "Seguridad industrial",
        "LGM Import",
        Decimal("1.07"),
        "Lentes de proteccion para soldadura",
        "Unidad",
    ),
    ProductoPrueba(
        "GUA-100",
        "GUANTE DE CARNAZA REFORZADA P/SOLDADURA",
        "LGM",
        "Seguridad industrial",
        "LGM Import",
        Decimal("7.67"),
        "Guante de carnaza para soldador",
        "Par",
    ),
    ProductoPrueba(
        "ND-026B",
        "CASCO DE SEGURIDAD PLASTICO ALA COMPLETA BLANCO",
        "LGM",
        "Seguridad industrial",
        "LGM Import",
        Decimal("18.51"),
        "Casco de proteccion para obra",
        "Unidad",
    ),
    # Tornilleria
    ProductoPrueba(
        "4100063000A3",
        "TUERCAS HEX G2 UNC ZINC 1/4 20 UND",
        "TAMBOTORCA",
        "Tornilleria",
        "Tamboterca",
        Decimal("3.44"),
        "Tuercas hexagonales galvanizadas",
        "Blister de 20 unidades",
    ),
    ProductoPrueba(
        "2121063038A3",
        "TORNILLO METAL GOTA SEBO 1/4 X 1-1/2 6 UND",
        "TAMBOTORCA",
        "Tornilleria",
        "Tamboterca",
        Decimal("4.13"),
        "Tornillo para metal con cabeza gota de sebo",
        "Blister de 6 unidades",
    ),
    ProductoPrueba(
        "5060014000A3",
        'ARANDELA PLANA 1/4" ZINC',
        "TAMBOTORCA",
        "Tornilleria",
        "Tamboterca",
        Decimal("6.78"),
        "Arandela plana de zinc",
        "Blister",
    ),
    ProductoPrueba(
        "E0600000190",
        'ANCLAJE MARIPOSA C/TORNILLO 5/16" (M8)',
        "FFMJ",
        "Tornilleria",
        "FFMJ Ferreteria",
        Decimal("0.80"),
        "Anclaje de mariposa con tornillo",
        "Unidad",
    ),
    ProductoPrueba(
        "2101063063A3",
        "TORNILLO METAL CABEZA REDONDA 1/4 X 2-1/2",
        "TAMBOTORCA",
        "Tornilleria",
        "Tamboterca",
        Decimal("5.07"),
        "Tornillo de metal de cabeza redonda",
        "Blister de 6 unidades",
    ),
    # Automotriz y jardin
    ProductoPrueba(
        "EURO-140W-P",
        "ACEITE AUTOMOTRIZ SAE 140 DIFERENCIALES PAILA 19 LITROS",
        "LGM",
        "Automotriz",
        "LGM Import",
        Decimal("105.17"),
        "Aceite para diferencial de vehiculo",
        "Paila de 19 litros",
    ),
    ProductoPrueba(
        "FB-1000",
        'FILTRO DE AGUA 1/2" PARA TANQUE TUBERIA Y CISTERNA',
        "LGM",
        "Plomeria",
        "LGM Import",
        Decimal("8.52"),
        "Filtro de agua para tanque y cisterna",
        "Unidad",
    ),
    ProductoPrueba(
        "C01153",
        'DISCO DE CADENA PARA DESMALEZADORA 9" X 20 DIENTES',
        "LGM",
        "Jardin",
        "LGM Import",
        Decimal("9.99"),
        "Disco de corte para desmalezadora",
        "Unidad",
    ),
    ProductoPrueba(
        "30-022",
        'TIJERA DE JARDIN 20" EXXEL',
        "EXXEL",
        "Jardin",
        "La Fuente",
        Decimal("8.17"),
        "Tijera de podar para jardin",
        "Unidad",
    ),
    ProductoPrueba(
        "54-205",
        "CARRETILLA PLEGABLE MULTIFUNCION EXXEL",
        "EXXEL",
        "Jardin",
        "La Fuente",
        Decimal("119.92"),
        "Carretilla plegable para carga",
        "Unidad",
    ),
    ProductoPrueba(
        "43-070",
        "BOMBA MANUAL P/BARRIL PALANCA ACERO EXXEL",
        "EXXEL",
        "Jardin",
        "La Fuente",
        Decimal("23.70"),
        "Bomba manual para trasvasar liquido de barril",
        "Unidad",
    ),
)


# ---------------------------------------------------------------------------
# Consultas representativas: exactas, parciales, codigos, mayusculas,
# acentos, sinonimos y casos sin resultados.
# ---------------------------------------------------------------------------

CONSULTAS_REPRESENTATIVAS: tuple[ConsultaCalidad, ...] = (
    # Coincidencia exacta por nombre
    ConsultaCalidad(
        "manguera de riego",
        "exacta",
        ("M110150",),
        nota="El nombre contiene la frase completa",
    ),
    ConsultaCalidad(
        "taladro rotativo",
        "exacta",
        ("PN202422",),
        nota="Herramienta electrica del catalogo",
    ),
    ConsultaCalidad(
        "casco de seguridad",
        "exacta",
        ("ND-026B",),
        nota="Equipo de proteccion personal",
    ),
    ConsultaCalidad(
        "valvula check",
        "exacta",
        ("A0300000155",),
        nota="Valvula de retencion de bronce",
    ),
    ConsultaCalidad(
        "aceite automotriz",
        "exacta",
        ("EURO-140W-P",),
        nota="Producto automotriz",
    ),
    ConsultaCalidad(
        "pistola de silicon",
        "exacta",
        ("RT-5502-20W", "30-103"),
        nota="Dos presentaciones del mismo producto",
    ),
    # Coincidencia parcial: el texto no es una palabra completa del nombre
    ConsultaCalidad(
        "manguer",
        "parcial",
        ("M110150", "MAN-808", "MC5008"),
        nota="Prefijo de manguera; exige el respaldo ILIKE",
    ),
    ConsultaCalidad(
        "tornill",
        "parcial",
        ("2121063038A3", "2101063063A3", "E0600000190"),
        nota="Prefijo de tornillo",
    ),
    ConsultaCalidad(
        "abrazader",
        "parcial",
        ("ABR-108",),
        nota="Prefijo de abrazadera",
    ),
    ConsultaCalidad(
        "destornill",
        "parcial",
        ("F0300000012", "51-062"),
        nota="Prefijo de destornillador",
    ),
    ConsultaCalidad(
        "cement",
        "parcial",
        ("CEM-001",),
        nota="Prefijo de cemento",
    ),
    # Coincidencia por codigo
    ConsultaCalidad("M110150", "codigo", ("M110150",), nota="Codigo real"),
    ConsultaCalidad("ABR-108", "codigo", ("ABR-108",), nota="Codigo real"),
    ConsultaCalidad("PN202422", "codigo", ("PN202422",), nota="Codigo real"),
    # Mayusculas y minusculas
    ConsultaCalidad("TALADRO ROTATIVO", "mayusculas", ("PN202422",)),
    ConsultaCalidad("MANGUERA DE RIEGO", "mayusculas", ("M110150",)),
    ConsultaCalidad("Casco De Seguridad", "mayusculas", ("ND-026B",)),
    # Acentos: el catalogo suele estar sin tildes
    ConsultaCalidad("válvula check", "acento", ("A0300000155",)),
    ConsultaCalidad("sifón corrugado", "acento", ("A0400000073",)),
    ConsultaCalidad("extensión eléctrica", "acento", ("EXT-004",)),
    # Sinonimos morfologicos: el diccionario espanol debe resolver plurales
    ConsultaCalidad("mangueras", "sinonimo_morfologico", ("M110150", "MAN-808", "MC5008")),
    ConsultaCalidad("tornillos", "sinonimo_morfologico", ("2121063038A3", "2101063063A3")),
    ConsultaCalidad("pinturas", "sinonimo_morfologico", ("PIN-946",)),
    ConsultaCalidad("llaves", "sinonimo_morfologico", ("JUE-205", "A0500000005")),
    ConsultaCalidad("guantes", "sinonimo_morfologico", ("F0200000011", "GUA-100")),
    # Sinonimos semanticos: no comparten raiz con el nombre del producto
    ConsultaCalidad(
        "llave de paso",
        "sinonimo_semantico",
        ("A0300000155", "A0500000005"),
        nota="En la ferreteria se pide como llave de paso",
    ),
    ConsultaCalidad(
        "desarmador",
        "sinonimo_semantico",
        ("F0300000012", "51-062"),
        nota="Nombre coloquial del destornillador",
    ),
    ConsultaCalidad(
        "foco",
        "sinonimo_semantico",
        ("KS-78004",),
        nota="Nombre coloquial del bombillo",
    ),
    ConsultaCalidad(
        "tuberia",
        "sinonimo_semantico",
        ("TUB-006", "F-1628", "A0300000407"),
        nota="Termino general para tubos y conexiones",
    ),
    ConsultaCalidad(
        "alambre electrico",
        "sinonimo_semantico",
        ("EL-0036",),
        nota="El catalogo lo registra como cable",
    ),
    # Sin resultados: el buscador debe responder vacio, no inventar
    ConsultaCalidad("helicoptero", "sin_resultados", ()),
    ConsultaCalidad("uranio enriquecido", "sin_resultados", ()),
    ConsultaCalidad("zzz-consulta-inexistente", "sin_resultados", ()),
    ConsultaCalidad("repuesto para nave espacial", "sin_resultados", ()),
)


# Consultas rapidas para la medicion de latencia. Incluyen una consulta de un
# solo caracter, que es el peor caso del respaldo ILIKE, y una sin resultados.
CONSULTAS_LATENCIA: tuple[str, ...] = (
    "a",
    "m",
    "manguera",
    "manguera de riego",
    "tornillo",
    "taladro",
    "pintura",
    "cable",
    "cemento",
    "helicoptero",
)


# Sufijos controlados para ampliar el catalogo sin perder vocabulario real.
_CALIBRES = (
    '1/8"',
    '1/4"',
    '3/8"',
    '1/2"',
    '3/4"',
    '1"',
    '1-1/4"',
    '1-1/2"',
    '2"',
    '3"',
    '4"',
)

_ACABADOS = (
    "GALVANIZADO",
    "INOXIDABLE",
    "REFORZADO",
    "ESTANDAR",
    "PESADO",
    "LIGERO",
    "INDUSTRIAL",
    "DOMESTICO",
    "PROFESIONAL",
    "ECONOMICO",
)


def construir_catalogo_escala(
    total: int = 8_000,
    base: tuple[ProductoPrueba, ...] = PRODUCTOS_REPRESENTATIVOS,
) -> list[ProductoPrueba]:
    """Amplia el catalogo base a ``total`` fichas deterministas.

    Las variantes agregan calibres y acabados reales de ferreteria para que el
    ``tsvector`` tenga una distribucion de terminos parecida a la del catalogo
    real. Los codigos son unicos y el resultado es estable entre ejecuciones.
    """
    if total <= 0:
        raise ValueError("El total de productos debe ser mayor que cero")
    if not base:
        raise ValueError("El catalogo base no puede estar vacio")

    catalogo: list[ProductoPrueba] = []
    nombres_usados: set[str] = set()
    indice = 0
    while len(catalogo) < total:
        original = base[indice % len(base)]
        vuelta = indice // len(base)
        if vuelta == 0:
            nombre = original.nombre
        else:
            calibre = _CALIBRES[(vuelta - 1) % len(_CALIBRES)]
            acabado = _ACABADOS[
                ((vuelta - 1) // len(_CALIBRES)) % len(_ACABADOS)
            ]
            nombre = f"{original.nombre} {calibre} {acabado}"

        # Cuando se agotan las combinaciones de calibre y acabado, el modelo
        # distingue la ficha sin inventar un producto distinto.
        base_nombre = nombre
        repeticion = 2
        while nombre in nombres_usados:
            nombre = f"{base_nombre} MODELO {repeticion}"
            repeticion += 1
        nombres_usados.add(nombre)

        catalogo.append(
            ProductoPrueba(
                codigo=f"MED-{len(catalogo) + 1:06d}",
                nombre=nombre,
                marca=original.marca,
                categoria=original.categoria,
                proveedor=original.proveedor,
                precio=original.precio + Decimal(vuelta) * Decimal("0.37"),
                descripcion=original.descripcion,
                presentacion=original.presentacion,
                stock=original.stock,
            )
        )
        indice += 1
    return catalogo
