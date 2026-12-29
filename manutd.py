import os
import sqlite3
import pandas as pd
import soccerdata as sd
from google import genai

# 1. Pobranie aktualnego sezonu z Understat (brak blokady CAPTCHA jak na FBref)
understat = sd.Understat(leagues="ENG-Premier League", seasons="2026-2027")

# Tabela MECZE
schedule = understat.read_schedule().reset_index()
utd_mecze = schedule[(schedule["home_team"] == "Manchester United") | (schedule["away_team"] == "Manchester United")].copy()
# Filtrujemy tylko rozegrane mecze (gdzie jest już wynik)
utd_mecze = utd_mecze.dropna(subset=["home_goals", "away_goals"])

df_mecze = utd_mecze[["game_id", "date", "home_team", "away_team", "home_goals", "away_goals"]].copy()
df_mecze["teren"] = df_mecze["home_team"].apply(lambda x: "Dom" if x == "Manchester United" else "Wyjazd")
df_mecze["przeciwnik"] = df_mecze.apply(lambda r: r["away_team"] if r["home_team"] == "Manchester United" else r["home_team"], axis=1)
df_mecze["wynik"] = df_mecze["home_goals"].astype(int).astype(str) + ":" + df_mecze["away_goals"].astype(int).astype(str)
df_mecze = df_mecze[["game_id", "date", "teren", "przeciwnik", "wynik"]].rename(columns={"game_id": "mecz_id", "date": "data"})

# Tabela WYSTEPY (statystyki zawodników w każdym meczu)
player_stats = understat.read_player_match_stats().reset_index()
utd_wystepy = player_stats[player_stats["team"] == "Manchester United"].copy()

# Tabela ZAWODNICY
df_zawodnicy = utd_wystepy[["player_id", "player", "position"]].drop_duplicates(subset=["player_id"]).copy()
df_zawodnicy.columns = ["zawodnik_id", "nazwisko", "pozycja"]

# Czyszczenie kolumn występów
df_wystepy = utd_wystepy[["game_id", "player_id", "minutes", "goals", "assists", "xg", "xa", "shots", "key_passes"]].copy()
df_wystepy.columns = ["mecz_id", "zawodnik_id", "minuty", "gole", "asysty", "xg", "xa", "strzaly", "kluczowe_podania"]

# Zapis czystych tabel CSV do repozytorium
os.makedirs("data", exist_ok=True)
df_mecze.to_csv("data/mecze.csv", index=False)
df_zawodnicy.to_csv("data/zawodnicy.csv", index=False)
df_wystepy.to_csv("data/wystepy.csv", index=False)

# 2. Relacyjna baza SQL w pamięci (JOIN na 3 tabelach + normalizacja per 90 min)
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
    SUM(w.gole) AS gole,
    ROUND(SUM(w.xg + w.xa) * 90.0 / SUM(w.minuty), 2) AS xg_xa_per_90,
    ROUND(SUM(w.kluczowe_podania) * 90.0 / SUM(w.minuty), 1) AS klucz_podania_per_90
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
Jesteś analitykiem danych w sztabie szkoleniowym. Na podstawie aktualnych statystyk z bieżącego sezonu zawodników Manchesteru United (przeliczonych na 90 minut gry, minimum 180 rozegranych minut), przygotuj zwięzły raport dla trenera.

Zasady:
- Prosty, piłkarski język bez żargonu technicznego.
- Wskaż 2 liderów napędzających grę ofensywną (xG + xA na 90 min).
- Wskaż 1 zawodnika wyróżniającego się kreowaniem sytuacji (kluczowe podania na 90 min).
- Maksymalnie 150 słów.

Tabela statystyk:
{tabela_md}
"""

response = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=prompt,
)

# 4. Zapis raportu Markdown
with open("RAPORT_TRENERSKI.md", "w", encoding="utf-8") as f:
    f.write("# Automatyczny Raport Taktyczny – Manchester United (Sezon 2026/27)\n\n")
    f.write("## Wnioski dla sztabu szkoleniowego (AI)\n")
    f.write(response.text + "\n\n")
    f.write("## Zestawienie statystyk (SQL per 90 min)\n")
    f.write(tabela_md + "\n")

print("Sukces! Zaktualizowano RAPORT_TRENERSKI.md na podstawie aktualnych meczów.")

