# Clinic Scribe: Rencontre Notée sur Place

![Clinic Scribe: Rencontre Notée sur Place](docs/banner.svg)

Una capa de estructuración y registro local para las notas de
encuentros clínicos. Entra el texto de las transcripciones; sale
una nota borrador estructurada y un registro fechado. Todo
funciona por completo en hardware local solo con la biblioteca
estándar de Python: ningún audio sale del edificio porque ningún
audio entra en el sistema, y no se hace ninguna llamada de red
en ninguna parte.

## Qué hace el sistema

- Lee un CSV de encuentros, un paquete de plantillas por
  especialidad, y el archivo de texto de transcripción nombrado
  por cada fila.
- Rechaza cualquier encuentro cuya fila no registra
  consentimiento. El rechazo ocurre antes de abrir el archivo
  de transcripción, y el registro nombra el encuentro rechazado.
- Estructura cada transcripción en las secciones del paquete de
  plantillas (antecedentes, exploración, evaluación, plan, o el
  conjunto propio del paquete) mediante las reglas de
  encabezados y palabras clave del paquete, en francés y en
  inglés, acentos incluidos.
- Vincula cada enunciado del borrador con la línea de
  transcripción que lo respalda. Un pasaje que ninguna regla
  puede ubicar se marca como no respaldado y queda fuera de la
  nota. Un campo de plantilla sin línea que lo respalde se
  enumera como faltante. Marcado, nunca rellenado por invención.
- Redacta los documentos complementarios que el paquete pide
  (carta de derivación, resumen de renovación de receta, hoja
  de instrucciones para el paciente), y solo a partir de
  contenido respaldado. Un documento complementario sin
  contenido respaldado se registra como no generado, con la
  razón.
- Clasifica cada borrador sin firmar en una etapa de
  seguimiento de firma según la fecha de ejecución: recordatorio
  el mismo día, recordatorio al día siguiente, escalación.
- Escribe un registro fechado por clínica, en Markdown y JSON:
  encuentros registrados, rechazos, borradores producidos,
  minutos desde el fin del encuentro hasta la firma cuando
  existen ambas horas, pasajes marcados, campos faltantes, y la
  tasa de firma el mismo día.

## Ejecución

```bash
cd clinic-scribe
python -m clinic_scribe samples/encounters-sample.csv \
    --packs samples/packs \
    --transcripts samples/transcripts \
    --out out --today 2026-12-13
python -m unittest discover -s tests -v
```

`--packs` acepta un archivo JSON de plantilla o un directorio
de plantillas, ordenadas por especialidad. `--today` fija la
fecha de referencia para la clasificación de seguimientos; sin
ella, se usa la fecha real actual.

## Datos de entrada

Columnas del CSV de encuentros: `encounter_id, clinic, clinician,
specialty, date, end_time, consent_recorded, transcript_ref,
signed_time`. El consentimiento cuenta como registrado solo
para yes, oui, true, 1, y u o. `signed_time` permanece en blanco
mientras una nota no esté firmada, y luego contiene una fecha
y hora (`2026-12-12 11:08`) o una hora sola leída en relación
con la fecha del encuentro.

Un paquete de plantillas es un archivo JSON que nombra su
especialidad, sus secciones con encabezados y palabras clave en
cualquier mezcla de francés e inglés, los campos que cada
sección debe contener con sus propias palabras clave y una
marca de obligatoriedad, y los documentos complementarios que
el paquete pide. Dos paquetes ficticios se incluyen en
`samples/packs/` (medicina general, fisioterapia). Todas las
clínicas, todo el personal clínico y todas las transcripciones
de los ejemplos son ficticios.

## Límites, con honestidad

- El texto de transcripción es el dato de entrada. Este sistema
  no captura audio ni transcribe nada. La transcripción es la
  capa posterior nombrada: reconocimiento de voz local en el
  hardware propio de la clínica, con aceleración por GPU donde
  la clínica dispone de ella. Nada en este sistema finge ese
  paso.
- La estructuración se basa en reglas, a partir de los
  encabezados y las palabras clave propios del paquete. No
  interviene ningún modelo clínico. Una secuencia iniciada por
  un encabezado se mantiene hasta el encabezado siguiente; una
  secuencia iniciada por una palabra clave cede ante una línea
  que obtiene una puntuación estrictamente mayor para otra
  sección. Un dictado que no sigue ninguno de los dos patrones
  termina en la lista de marcados, para que una persona lo
  ubique.
- El respaldo de un campo es evidencia por palabra clave, no
  juicio clínico. Un campo puede contar como respaldado con una
  línea débil, y un hallazgo real formulado fuera de las
  palabras clave del paquete cuenta como faltante. El paquete
  es configuración propia de cada clínica, ajustada en la
  puesta en servicio.
- La persona clínica revisa, edita y firma cada nota. El
  diagnóstico y el tratamiento quedan en manos de la persona
  clínica, nunca de la máquina. Un borrador sin firmar es un
  borrador, no un registro.
- Un solo CSV, archivos locales, una sola ejecución. Sin
  cuentas, sin horarios, sin flujo en directo desde ningún
  sistema de clínica.
