# IND-05 (RF-18) Costos de alimentacion, ingresos y utilidad del rancho

Pantalla: `/costos` · API: `/api/costos` · Logica: `backend/app/services/costos.py` · Pruebas: `backend/tests/test_costos.py`

## Formulas (Excel del Mtro. Melendez, hojas Parametros y Ciclo)

- kg tal como se ofrece = kg de materia seca (MS) / % MS de la dieta
- Costo de una etapa = animales x dias x kg MS/animal/dia / % MS x precio por kg (tabla F de la hoja Ciclo, 9 etapas)
- Precio por kg de una formula = suma(% inclusion x precio del ingrediente) / suma(% inclusion). El precio es el que captura cada productor para su rancho; el % de proteina es fijo del catalogo.
- Costo del periodo = costo del ciclo x dias del periodo / dias del ciclo (empadre a empadre)
- Ingreso de una venta = kg x precio en pie. Si en Bajas se capturo el precio total de la venta, se usa ese; si no, se estima con el ultimo peso x $50/kg (precio de referencia del Excel).
- Utilidad = ingresos - costo de alimentacion - otros costos

## Comprobacion contra el Excel (10 vientres iniciales)

| Concepto | Excel | App |
|---|---|---|
| Engorda - corderos: kg MS | 1,335 | 1,335.34 |
| Engorda - corderos: kg tal como se ofrece | 1,500 | 1,500.38 |
| Engorda - corderos: costo | $9,752 | $9,752.48 |
| Total del ciclo: kg MS | 6,214 | 6,213.85 |
| Total del ciclo: kg tal como se ofrece | 6,922 | 6,922.28 |
| Total del ciclo: costo | $22,016 | $22,015.97 |
| Margen sobre costo de alimento (seccion G) | $203.81 | $203.81 |

## Aviso en pantalla

Mientras no se capturen otros costos, la pantalla avisa que la utilidad solo incluye el costo de alimentacion (medicinas, mano de obra y transporte no estan incluidos). Si se escribe un monto en "Otros costos del periodo", se resta y el aviso desaparece.

## Pregunta abierta para los asesores

1. Ademas de la alimentacion, que otros costos deben entrar en la utilidad: medicinas y vacunas, mano de obra, transporte, renta, luz y agua, compra de sementales?
2. El ingreso por ovejas de desecho vendidas al rastro, debe contar? El Excel lo suma ($30/kg), pero hoy Bajas solo guarda precio en las ventas.
3. Para los dias de lactancia se usa los dias de destete del rancho (75 por omision); el Excel usa 60. Esta bien?

## Pendiente que depende de ALI-02

Las formulas por etapa se eligen en la pantalla. Cuando ALI-02 guarde que formula usa cada etapa (y su % de materia seca), `categorias_con_formulas` puede leerla directo sin cambiar las formulas de costo.
