import os
import sqlite3
import pandas as pd
import soccerdata as sd
from google import genai

# 1. Pobranie aktualnych danych z FBref
fbref = sd.FBref(leagues="ENG-Premier League", seasons="2026-2027")

mecze_raw = fbref.read_team_match_stats(team="Manchester Utd").reset_index()
df_mecze = mecze_raw[["game", "date", "venue", "opponent", "result"]].copy()
df_mecze.columns = ["mecz_id", "data", "teren", "przeciwnik", "wynik"]

wystepy_raw = fbref.read_player_match_stats(stat_type="summary").reset_index()
wystepy_utd = wystepy_raw[wystepy_raw["team"] == "Manchester Utd"].copy()
wystepy_utd.columns = ['_'.join(col).strip('_') if isinstance(col, tuple) else col for col in wystepy_utd.columns]

df_zawodnicy = wystepy_utd[["player", "pos"]].drop_duplicates(subset=["player"]).copy()
df_zawodnicy["zawodnik_id"] = range(1, len(df_zawodnicy) + 1)
df_zawodnicy.columns = ["nazwisko", "pozycja", "zawodnik_id"]

df_wystepy = wystepy_utd.merge(df_zawodnicy, left_on="player", right_on="nazwisko")
df_wystepy = df_wystepy[["game", "zawodnik_id", "min", "Expected_xG", "Expected_xAG", "Progression_PrgP"]].copy()
df_wystepy.columns = ["mecz_id", "zawodnik_id", "minuty", "xg", "xa", "podania_progresywne"]

# Zapis czystych tabel CSV jako backup w repozytorium
os.makedirs("data", exist_ok=True)
df_mecze.to_csv("data/mecze.csv", index=False)
df_zawodnicy.to_csv("data/zawodnicy.csv", index=False)
df_wystepy.to_csv("data/wystepy.csv", index=False)

# 2. Relacyjna baza SQL w pamięci i agregacja danych
conn = sqlite3.connect(":memory:")
df_mecze.to_sql("mecze", conn, index=False)
df_zawodnicy.to_sql("zawodnicy", conn, index=False)
df_wystepy.to_sql("wystepy", conn, index=False)

zapytanie_sql = """
SELECT 
    z.nazwisko,
    z.pozycja,
    COUNT(w.mecz_id) AS mecze,
    SUM(w.minuty) AS minuty,
    ROUND(SUM(w.xg + w.xa) * 90.0 / SUM(w.minuty), 2) AS xg_xa_per_90,
    ROUND(SUM(w.podania_progresywne) * 90.0 / SUM(w.minuty), 1) AS prog_podania_per_90
FROM wystepy w
JOIN zawodnicy z ON w.zawodnik_id = z.zawodnik_id
JOIN mecze m ON w.mecz_id = m.mecz_id
GROUP BY z.zawodnik_id, z.nazwisko, z.pozycja
HAVING SUM(w.minuty) >= 180
ORDER BY xg_xa_per_90 DESC;
"""

df_analiza = pd.read_sql_query(zapytanie_sql, conn)
tabela_md = df_analiza.to_markdown(index=False)

# 3. Generowanie wniosków przez darmowe Gemini API
client = genai.Client()
prompt = f"""
Jesteś analitykiem danych w sztabie szkoleniowym. Na podstawie aktualnych statystyk sezonowych zawodników Manchesteru United (przeliczonych na 90 minut gry, minimum 180 rozegranych minut), przygotuj zwięzły raport dla trenera.

Zasady:
- Prosty, piłkarski język bez żargonu technicznego.
- Wskaż 2 liderów napędzających grę ofensywną.
- Wskaż 1 zawodnika z drugiej linii/obrony wyróżniającego się progresją piłki.
- Maksymalnie 150 słów.

Tabela statystyk:
{tabela_md}
"""

response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=prompt,
)

# 4. Zapis gotowego raportu do pliku Markdown w repozytorium
with open("RAPORT_TRENERSKI.md", "w", encoding="utf-8") as f:
    f.write("# Automatyczny Raport Taktyczny – Manchester United\n\n")
    f.write("## Wnioski dla sztabu szkoleniowego (AI)\n")
    f.write(response.text + "\n\n")
    f.write("## Zestawienie statystyk (SQL per 90 min)\n")
    f.write(tabela_md + "\n")

print("Zaktualizowano RAPORT_TRENERSKI.md oraz pliki CSV.")
