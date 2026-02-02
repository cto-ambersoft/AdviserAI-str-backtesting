# import ccxt
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import json

# =====================================================
# CONFIG
# =====================================================
symbol = "LINK/USDT"
timeframe = "1h"
limit = 6000

EMA_PERIOD = 50
ATR_PERIOD = 14

IMPULSE_ATR = 1.5
OB_BUFFER_ATR = 0.15

# ---- TP STRUCTURE ----
TP_LEVELS = [
    (0.6, 0.30),  # TP1: 30%
    (1.2, 0.40),  # TP2: 40%
    (2.0, 0.30),  # TP3: 30%
]

SLTP_BAR_WIDTH = 14
ONE_TRADE_PER_OB = True


# =====================================================
# LOAD DATA
# =====================================================
def load_from_csv(filepath, tf=None):
    """
    Загружает данные из CSV файла

    Parameters:
    filepath (str): путь к CSV файлу
    tf: параметр оставлен для совместимости, не используется

    Returns:
    pd.DataFrame: DataFrame с данными OHLCV
    """
    # Загружаем данные из CSV
    df = pd.read_csv(filepath)

    # Объединяем колонки Date и Time в одну колонку datetime
    # В зависимости от форматы данных в вашем CSV
    if 'Date' in df.columns and 'Time' in df.columns:
        # Если есть отдельные колонки Date и Time
        df['ts'] = pd.to_datetime(df['Date'] + ' ' + df['Time'])
        # Удаляем исходные колонки Date и Time
        df.drop(['Date', 'Time'], axis=1, inplace=True)
    elif 'Date' in df.columns:
        # Если есть только колонка Date
        df['ts'] = pd.to_datetime(df['Date'])
        df.drop(['Date'], axis=1, inplace=True)

    # Переименовываем колонки для единообразия с исходным форматом
    column_mapping = {
        'Open': 'open',
        'High': 'high',
        'Low': 'low',
        'Close': 'close',
        'TotalVolume': 'volume'
    }

    df.rename(columns=column_mapping, inplace=True)

    # Устанавливаем ts в качестве индекса
    df.set_index('ts', inplace=True)

    # Сортируем по времени (на всякий случай)
    df.sort_index(inplace=True)

    return df


# Пример использования
csv_filepath = r'C:\Users\beethowen\Desktop\BTCUSDT-Hover-Trade.txt'
df = load_from_csv(csv_filepath)
print(df.head())
print(f"\nЗагружено {len(df)} строк")
print(f"Диапазон дат: {df.index.min()} - {df.index.max()}")

# =====================================================
# INDICATORS (правильно, без look-ahead)
# =====================================================
df["EMA"] = df["close"].ewm(span=EMA_PERIOD, adjust=False).mean()

# ATR правильно рассчитан (использует только исторические данные)
high_low = df['high'] - df['low']
high_close_prev = (df['high'] - df['close'].shift(1)).abs()
low_close_prev = (df['low'] - df['close'].shift(1)).abs()

tr = pd.concat([high_low, high_close_prev, low_close_prev], axis=1).max(axis=1)
df["ATR"] = tr.rolling(ATR_PERIOD).mean()

# =====================================================
# ORDER BLOCKS - ИСПРАВЛЕННАЯ ВЕРСИЯ БЕЗ LOOK-AHEAD
# =====================================================
# ВАЖНО: Определяем блоки ТОЛЬКО на основе исторических данных
df["bull_low"] = np.nan
df["bull_high"] = np.nan
df["bear_low"] = np.nan
df["bear_high"] = np.nan

# Вместо look-ahead используем задержку (lag) - узнаем о блоке только на следующей свече
for i in range(2, len(df) - 2):
    current_bar = df.iloc[i]

    # Для бычьего блока: сильный рост от low к high
    if current_bar["high"] - current_bar["low"] > IMPULSE_ATR * df["ATR"].iloc[i]:
        # Усиленный бычий бар (большой диапазон) с закрытием в нижней части
        if current_bar["close"] < current_bar["open"]:
            # Помечаем на СЛЕДУЮЩЕЙ свече (i+1), чтобы избежать look-ahead
            df.loc[df.index[i + 1], ["bull_low", "bull_high"]] = (
                current_bar["low"],
                current_bar["high"]
            )

    # Для медвежьего блока: сильное падение от high к low
    if current_bar["high"] - current_bar["low"] > IMPULSE_ATR * df["ATR"].iloc[i]:
        # Усиленный медвежий бар (большой диапазон) с закрытием в верхней части
        if current_bar["close"] > current_bar["open"]:
            # Помечаем на СЛЕДУЮЩЕЙ свече (i+1)
            df.loc[df.index[i + 1], ["bear_low", "bear_high"]] = (
                current_bar["low"],
                current_bar["high"]
            )

# Forward fill только после того, как блок был идентифицирован
df[["bull_low", "bull_high", "bear_low", "bear_high"]] = \
    df[["bull_low", "bull_high", "bear_low", "bear_high"]].ffill()

# =====================================================
# BACKTEST — 1 SL + 3 TP (теперь без look-ahead)
# =====================================================
trades = []
position = None
used_ob = set()

# Проходим по данным строго слева направо
for i in range(1, len(df)):
    row = df.iloc[i]
    prev = df.iloc[i - 1]

    # -------- ENTRY --------
    if position is None:
        # LONG ENTRY
        if not pd.isna(prev["bull_low"]) and not pd.isna(prev["bull_high"]):
            if (
                    prev["bull_low"] < prev["close"] < prev["bull_high"]
                    and prev["close"] > prev["EMA"]
            ):
                ob_id = ("bull", prev["bull_low"], prev["bull_high"])
                if not ONE_TRADE_PER_OB or ob_id not in used_ob:
                    # Вход по открытию текущего бара
                    entry = row["open"]
                    sl = prev["bull_low"] - OB_BUFFER_ATR * prev["ATR"]

                    tps = [
                        float(entry + m * prev["ATR"])  # Преобразуем в float
                        for m, _ in TP_LEVELS
                    ]

                    position = {
                        "side": "LONG",
                        "entry": float(entry),  # Преобразуем в float
                        "sl": float(sl),  # Преобразуем в float
                        "tps": tps,
                        "tp_hits": [False] * len(tps),
                        "fractions": [f for _, f in TP_LEVELS],
                        "entry_time": df.index[i],
                        "remaining": 1.0,
                        "pnl": 0.0,
                        "ob_low": float(prev["bull_low"]),  # Преобразуем
                        "ob_high": float(prev["bull_high"])  # Преобразуем
                    }
                    used_ob.add(ob_id)

    # -------- MANAGEMENT --------
    else:
        # STOP LOSS
        if row["low"] <= position["sl"]:
            position["pnl"] += (
                                       (position["sl"] - position["entry"]) /
                                       position["entry"]
                               ) * position["remaining"]

            trades.append({
                **position,
                "exit_time": df.index[i],
                "exit_type": "SL",
                "final_pnl": float(position["pnl"])  # Преобразуем
            })
            position = None
            continue

        # TAKE PROFITS
        for idx, tp in enumerate(position["tps"]):
            if not position["tp_hits"][idx] and row["high"] >= tp:
                frac = position["fractions"][idx]
                position["pnl"] += (
                                           (tp - position["entry"]) /
                                           position["entry"]
                                   ) * frac

                position["remaining"] -= frac
                position["tp_hits"][idx] = True

        # ALL TP HIT
        if all(position["tp_hits"]):
            trades.append({
                **position,
                "exit_time": df.index[i],
                "exit_type": "TP",
                "final_pnl": float(position["pnl"])  # Преобразуем
            })
            position = None

# =====================================================
# RESULTS - С ПРАВИЛЬНОЙ ПОДГОТОВКОЙ ДЛЯ CSV
# =====================================================
# Создаем список для хранения сделок с правильными типами данных
clean_trades = []

for trade in trades:
    clean_trade = {
        "side": trade["side"],
        "entry": trade["entry"],
        "sl": trade["sl"],
        "tps": json.dumps([float(tp) for tp in trade["tps"]]),  # Преобразуем в строку JSON
        "tp_hits": json.dumps([bool(hit) for hit in trade["tp_hits"]]),  # Преобразуем в строку JSON
        "fractions": json.dumps([float(f) for f in trade["fractions"]]),  # Преобразуем в строку JSON
        "entry_time": trade["entry_time"],
        "exit_time": trade["exit_time"],
        "exit_type": trade["exit_type"],
        "final_pnl": trade["final_pnl"],
        "ob_low": trade.get("ob_low", 0.0),
        "ob_high": trade.get("ob_high", 0.0),
        "remaining": trade.get("remaining", 0.0),
        "pnl": trade.get("pnl", 0.0)
    }
    clean_trades.append(clean_trade)

results = pd.DataFrame(clean_trades)

print("\n=== РЕЗУЛЬТАТЫ БЕЗ LOOK-AHEAD ===")
print("TRADES:", len(results))
if not results.empty:
    print("WINRATE:", round((results.final_pnl > 0).mean() * 100, 1), "%")
    print("AVG TRADE:", round(results.final_pnl.mean() * 100, 2), "%")

    # Дополнительная статистика
    print("\nДополнительная статистика:")
    print("Всего сделок:", len(results))
    print("Профитных:", len(results[results.final_pnl > 0]))
    print("Убыточных:", len(results[results.final_pnl <= 0]))
    print("Средний выигрыш:", round(results[results.final_pnl > 0].final_pnl.mean() * 100, 2), "%")
    print("Средний проигрыш:", round(results[results.final_pnl <= 0].final_pnl.mean() * 100, 2), "%")

    # Общий PnL (предполагая равный размер позиции)
    total_pnl = results.final_pnl.sum() * 100
    print(f"Общий PnL: {total_pnl:.2f}%")

    # Статистика по типам выхода
    print("\nСтатистика по типам выхода:")
    for exit_type in results["exit_type"].unique():
        exit_trades = results[results["exit_type"] == exit_type]
        print(
            f"  {exit_type}: {len(exit_trades)} сделок, Winrate: {round((exit_trades.final_pnl > 0).mean() * 100, 1)}%, Avg PnL: {round(exit_trades.final_pnl.mean() * 100, 2)}%")
else:
    print("Нет сделок для отображения")

# =====================================================
# ВИЗУАЛИЗАЦИЯ
# =====================================================
fig = go.Figure()

# Цена и EMA
fig.add_trace(go.Scatter(
    x=df.index, y=df["close"],
    name="Close", line=dict(color="gold", width=1)
))
fig.add_trace(go.Scatter(
    x=df.index, y=df["EMA"],
    name=f"EMA {EMA_PERIOD}", line=dict(color="deepskyblue", width=1)
))

# Order Blocks (визуализация для проверки)
# Показываем бычьи блоки
bull_blocks = df[~df["bull_low"].isna()]
if not bull_blocks.empty:
    fig.add_trace(go.Scatter(
        x=bull_blocks.index,
        y=bull_blocks["bull_low"],
        mode='markers',
        marker=dict(color='green', size=5, symbol='triangle-up'),
        name='Bull Block Low',
        opacity=0.5
    ))
    fig.add_trace(go.Scatter(
        x=bull_blocks.index,
        y=bull_blocks["bull_high"],
        mode='markers',
        marker=dict(color='green', size=5, symbol='triangle-down'),
        name='Bull Block High',
        opacity=0.5
    ))

# Сделки
for _, r in results.iterrows():
    entry_i = df.index.get_loc(r["entry_time"])
    end_i = min(entry_i + SLTP_BAR_WIDTH, len(df) - 1)
    x_end = df.index[end_i]

    # SL линия
    fig.add_trace(go.Scatter(
        x=[r["entry_time"], x_end],
        y=[r["sl"], r["sl"]],
        mode="lines",
        line=dict(color="red", dash="dash", width=1),
        hoverinfo="skip",
        showlegend=False
    ))

    # TP линии
    tps_list = json.loads(r["tps"])  # Преобразуем обратно из JSON
    for idx, tp in enumerate(tps_list):
        fig.add_trace(go.Scatter(
            x=[r["entry_time"], x_end],
            y=[tp, tp],
            mode="lines",
            line=dict(color="lime", dash="dot", width=1),
            hoverinfo="skip",
            showlegend=False,
            name=f"TP{idx + 1}" if idx == 0 else None
        ))

    # ENTRY точка
    tp_hits_list = json.loads(r["tp_hits"])
    tp_hits_count = sum(tp_hits_list)

    fig.add_trace(go.Scatter(
        x=[r["entry_time"]],
        y=[r["entry"]],
        mode="markers",
        marker=dict(color="white", size=10, symbol="circle"),
        hovertemplate=
        "<b>ENTRY</b><br>" +
        f"Side: {r['side']}<br>" +
        f"Entry: {r['entry']:.4f}<br>" +
        f"SL: {r['sl']:.4f}<br>" +
        f"OB Range: {r['ob_low']:.4f} - {r['ob_high']:.4f}<br>" +
        "<br>".join([
            f"TP{i + 1}: {tp:.4f}"
            for i, tp in enumerate(tps_list)
        ]) +
        "<extra></extra>",
        showlegend=False
    ))

    # EXIT точка
    fig.add_trace(go.Scatter(
        x=[r["exit_time"]],
        y=[r["entry"]],
        mode="markers",
        marker=dict(
            color="lime" if r["final_pnl"] > 0 else "red",
            size=12,
            symbol="x"
        ),
        hovertemplate=
        f"<b>EXIT ({r['exit_type']})</b><br>" +
        f"Total PnL: {r['final_pnl'] * 100:.2f}%<br>" +
        f"TP Hits: {tp_hits_count}/{len(tps_list)}<br>" +
        f"Exit Time: {r['exit_time']}<br>" +
        f"Duration: {(r['exit_time'] - r['entry_time']).total_seconds() / 3600:.1f} hours" +
        "<extra></extra>",
        showlegend=False
    ))

fig.update_layout(
    title=f"{symbol} {timeframe} — Order Block Strategy (без look-ahead)",
    template="plotly_dark",
    height=800,
    hovermode='x unified',
    xaxis_title="Time",
    yaxis_title="Price",
    showlegend=True
)

fig.update_xaxes(
    rangeslider_visible=False,
    rangeselector=dict(
        buttons=list([
            dict(count=1, label="1d", step="day", stepmode="backward"),
            dict(count=7, label="1w", step="day", stepmode="backward"),
            dict(count=1, label="1m", step="month", stepmode="backward"),
            dict(count=3, label="3m", step="month", stepmode="backward"),
            dict(step="all")
        ])
    )
)

fig.show()

# =====================================================
# СОХРАНЕНИЕ РЕЗУЛЬТАТОВ В CSV
# =====================================================
if not results.empty:
    # Создаем копию результатов для сохранения
    results_to_save = results.copy()

    # Конвертируем JSON строки обратно для лучшей читаемости в CSV
    # Но оставляем как JSON для сохранения структуры
    print("\nПервые 5 сделок для проверки формата:")
    print(results_to_save.head())

    # Сохраняем в CSV
    csv_filename = 'backtest_results_no_lookahead.csv'
    results_to_save.to_csv(csv_filename, index=False)
    print(f"\nРезультаты сохранены в {csv_filename}")

    # Также сохраняем расширенную версию с распакованными TP уровнями
    expanded_results = []
    for _, trade in results.iterrows():
        tps = json.loads(trade["tps"])
        fractions = json.loads(trade["fractions"])
        tp_hits = json.loads(trade["tp_hits"])

        base_trade = {
            "side": trade["side"],
            "entry": trade["entry"],
            "sl": trade["sl"],
            "entry_time": trade["entry_time"],
            "exit_time": trade["exit_time"],
            "exit_type": trade["exit_type"],
            "final_pnl": trade["final_pnl"],
            "ob_low": trade["ob_low"],
            "ob_high": trade["ob_high"]
        }

        # Добавляем каждый TP как отдельную строку
        for i, (tp, fraction, hit) in enumerate(zip(tps, fractions, tp_hits), 1):
            expanded_trade = base_trade.copy()
            expanded_trade.update({
                "tp_level": f"TP{i}",
                "tp_price": tp,
                "tp_fraction": fraction,
                "tp_hit": hit
            })
            expanded_results.append(expanded_trade)

    expanded_df = pd.DataFrame(expanded_results)
    expanded_csv_filename = 'backtest_results_expanded.csv'
    expanded_df.to_csv(expanded_csv_filename, index=False)
    print(f"Расширенные результаты сохранены в {expanded_csv_filename}")

    # Выводим сводку по сделкам
    print("\n=== СВОДКА СДЕЛОК ===")
    for idx, trade in results.iterrows():
        print(f"\nСделка #{idx + 1}:")
        print(f"  Сторона: {trade['side']}")
        print(f"  Вход: {trade['entry']:.4f} в {trade['entry_time']}")
        print(f"  Стоп-лосс: {trade['sl']:.4f}")
        print(f"  Выход: {trade['exit_type']} в {trade['exit_time']}")
        print(f"  PnL: {trade['final_pnl'] * 100:.2f}%")