import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import os
import glob
import json
from datetime import datetime

# =====================================================
# КОНФИГУРАЦИЯ - ИЗМЕНИТЕ ЗДЕСЬ СВОИ ПАРАМЕТРЫ
# =====================================================
STARTING_CAPITAL = 10000  # <-- ИЗМЕНИТЕ ЭТУ СТРОЙКУ НА НУЖНУЮ СУММУ
RISK_PER_TRADE = 0.5  # 0,01=1% риска на сделку


# =====================================================

# =====================================================
# ПОИСК И ЗАГРУЗКА CSV ФАЙЛОВ
# =====================================================
def find_backtest_files():
    """Находит все CSV файлы с результатами бэктеста в текущей директории"""
    patterns = [
        'backtest_results*.csv',
        'trades_results*.csv',
        '*_results*.csv'
    ]

    found_files = []

    for pattern in patterns:
        files = glob.glob(pattern)
        for file in files:
            if file.endswith('.csv') and os.path.exists(file):
                found_files.append(file)

    found_files = list(set(found_files))

    if not found_files:
        print("❌ Не найдено CSV файлов с результатами бэктеста")
        print("Поместите CSV файлы в ту же директорию, где находится этот скрипт")
        return []

    print(f"✅ Найдено {len(found_files)} CSV файлов:")
    for i, file in enumerate(found_files, 1):
        file_size = os.path.getsize(file) / 1024
        print(f"  {i}. {file} ({file_size:.1f} KB)")

    return found_files


def load_backtest_results(filepath):
    """Загружает результаты бэктеста из CSV файла"""
    try:
        df = pd.read_csv(filepath)

        required_cols = ['entry_time', 'exit_time', 'final_pnl']
        missing_cols = [col for col in required_cols if col not in df.columns]

        if missing_cols:
            print(f"⚠️  В файле {os.path.basename(filepath)} отсутствуют колонки: {missing_cols}")
            return None

        df['entry_time'] = pd.to_datetime(df['entry_time'])
        df['exit_time'] = pd.to_datetime(df['exit_time'])

        df = df.sort_values('entry_time').reset_index(drop=True)

        json_cols = ['tps', 'tp_hits', 'fractions']
        for col in json_cols:
            if col in df.columns and df[col].dtype == object:
                try:
                    df[col] = df[col].apply(lambda x: json.loads(x) if pd.notnull(x) else [])
                except:
                    print(f"⚠️  Не удалось распарсить колонку {col} в {os.path.basename(filepath)}")

        print(f"✅ Загружено {len(df)} сделок из {os.path.basename(filepath)}")
        print(f"   Диапазон дат: {df['entry_time'].min()} - {df['exit_time'].max()}")
        print(f"   Общий PnL: {df['final_pnl'].sum() * 100:.2f}%")

        return df

    except Exception as e:
        print(f"❌ Ошибка при загрузке файла {filepath}: {e}")
        return None


# =====================================================
# РАСЧЕТ ГРАФИКА ДОХОДНОСТИ
# =====================================================
def calculate_equity_curve_simple(df, initial_capital=STARTING_CAPITAL):
    """
    Более простой метод расчета кривой капитала
    """
    if df.empty:
        return pd.DataFrame()

    # Сортируем сделки по времени закрытия
    trades = df.sort_values('exit_time').copy().reset_index(drop=True)

    # Создаем список для хранения точек кривой капитала
    equity_points = [initial_capital]
    date_points = [trades['entry_time'].min() - pd.Timedelta(days=1)]

    current_capital = initial_capital

    for i, trade in trades.iterrows():
        # Добавляем точку перед сделкой
        equity_points.append(current_capital)
        date_points.append(trade['entry_time'])

        # Рассчитываем PnL
        pnl = trade['final_pnl']  # PnL в долях (например, 0.05 для 5%)

        # Риск фиксированный процент от начального капитала
        risk_amount = initial_capital * RISK_PER_TRADE
        pnl_amount = risk_amount * pnl

        current_capital += pnl_amount

        # Добавляем точку после сделки
        equity_points.append(current_capital)
        date_points.append(trade['exit_time'])

    # Добавляем последнюю точку
    if len(trades) > 0:
        equity_points.append(current_capital)
        date_points.append(trades['exit_time'].max() + pd.Timedelta(days=1))

    # Создаем DataFrame
    equity_df = pd.DataFrame({
        'date': date_points,
        'equity': equity_points
    })

    # Сортируем по дате
    equity_df = equity_df.sort_values('date').reset_index(drop=True)

    # Рассчитываем доходность
    equity_df['returns'] = equity_df['equity'].pct_change().fillna(0)

    return equity_df


# =====================================================
# РАСЧЕТ СТАТИСТИКИ
# =====================================================
def calculate_statistics(df, equity_df, initial_capital=STARTING_CAPITAL):
    """Рассчитывает статистику бэктеста"""
    stats = {}

    if df.empty:
        return stats

    # Основные метрики
    stats['total_trades'] = len(df)
    stats['profitable_trades'] = len(df[df['final_pnl'] > 0])
    stats['losing_trades'] = len(df[df['final_pnl'] <= 0])
    stats['win_rate'] = stats['profitable_trades'] / stats['total_trades'] * 100 if stats['total_trades'] > 0 else 0

    # PnL статистика
    stats['total_pnl_percent'] = df['final_pnl'].sum() * 100
    stats['avg_win_percent'] = df[df['final_pnl'] > 0]['final_pnl'].mean() * 100 if len(
        df[df['final_pnl'] > 0]) > 0 else 0
    stats['avg_loss_percent'] = df[df['final_pnl'] <= 0]['final_pnl'].mean() * 100 if len(
        df[df['final_pnl'] <= 0]) > 0 else 0

    profit_sum = df[df['final_pnl'] > 0]['final_pnl'].sum()
    loss_sum = df[df['final_pnl'] <= 0]['final_pnl'].sum()

    if abs(loss_sum) > 0:
        stats['profit_factor'] = abs(profit_sum / loss_sum)
    else:
        stats['profit_factor'] = float('inf')

    # По типам выхода
    if 'exit_type' in df.columns:
        exit_stats = {}
        for exit_type in df['exit_type'].unique():
            exit_trades = df[df['exit_type'] == exit_type]
            exit_stats[exit_type] = {
                'count': len(exit_trades),
                'win_rate': (exit_trades['final_pnl'] > 0).mean() * 100 if len(exit_trades) > 0 else 0,
                'avg_pnl': exit_trades['final_pnl'].mean() * 100 if len(exit_trades) > 0 else 0
            }
        stats['exit_type_stats'] = exit_stats

    # Статистика по кривой капитала
    if not equity_df.empty and len(equity_df) > 1:
        stats['final_equity'] = equity_df['equity'].iloc[-1]
        stats['total_return_percent'] = (stats['final_equity'] - initial_capital) / initial_capital * 100

        # Максимальная просадка
        equity_series = equity_df['equity']
        running_max = equity_series.expanding().max()
        drawdown = (equity_series - running_max) / running_max * 100
        stats['max_drawdown_percent'] = drawdown.min()
        stats['avg_drawdown_percent'] = drawdown.mean()

        # Максимальная и минимальная точка капитала
        stats['max_equity'] = equity_series.max()
        stats['min_equity'] = equity_series.min()

        # Волатильность и коэффициент Шарпа
        returns = equity_df['returns'].dropna()
        if len(returns) > 1:
            stats['volatility_annual'] = returns.std() * np.sqrt(252) * 100
            avg_daily_return = returns.mean()
            daily_volatility = returns.std()

            if daily_volatility > 0:
                stats['sharpe_ratio'] = avg_daily_return / daily_volatility * np.sqrt(252)
            else:
                stats['sharpe_ratio'] = 0
        else:
            stats['volatility_annual'] = 0
            stats['sharpe_ratio'] = 0

    return stats


# =====================================================
# ВИЗУАЛИЗАЦИЯ
# =====================================================
def create_equity_plot(equity_df, stats, filename="Неизвестный файл"):
    """Создает график кривой капитала"""
    if equity_df.empty or len(equity_df) < 2:
        print(f"⚠️  Недостаточно данных для создания графика капитала для {filename}")
        return None

    fig = make_subplots(
        rows=2, cols=1,
        shared_xaxes=True,
        vertical_spacing=0.05,
        subplot_titles=(f'Кривая капитала - {filename}', 'Просадка'),
        row_heights=[0.7, 0.3]
    )

    # Кривая капитала
    fig.add_trace(
        go.Scatter(
            x=equity_df['date'],
            y=equity_df['equity'],
            mode='lines',
            name='Капитал',
            line=dict(color='lime', width=2),
            fill='tozeroy',
            fillcolor='rgba(0, 255, 0, 0.1)'
        ),
        row=1, col=1
    )

    # Начальный капитал
    initial_capital = equity_df['equity'].iloc[0]
    fig.add_hline(
        y=initial_capital,
        line_dash="dash",
        line_color="white",
        opacity=0.5,
        row=1, col=1
    )

    # Расчет просадки
    equity_series = equity_df['equity']
    running_max = equity_series.expanding().max()
    drawdown = (equity_series - running_max) / running_max * 100

    # График просадки
    fig.add_trace(
        go.Scatter(
            x=equity_df['date'],
            y=drawdown,
            mode='lines',
            name='Просадка',
            line=dict(color='red', width=1.5),
            fill='tozeroy',
            fillcolor='rgba(255, 0, 0, 0.2)'
        ),
        row=2, col=1
    )

    # Максимальная просадка
    if len(drawdown) > 0:
        max_dd = drawdown.min()
        max_dd_idx = drawdown.idxmin()

        if max_dd_idx < len(equity_df):
            max_dd_date = equity_df['date'].iloc[max_dd_idx]

            fig.add_trace(
                go.Scatter(
                    x=[max_dd_date],
                    y=[max_dd],
                    mode='markers+text',
                    marker=dict(color='red', size=10),
                    text=[f'Max DD: {max_dd:.1f}%'],
                    textposition='top center',
                    showlegend=False
                ),
                row=2, col=1
            )

    # Настройки графика
    fig.update_layout(
        template='plotly_dark',
        height=800,
        hovermode='x unified',
        title_text=f"Анализ доходности - {filename}",
        showlegend=True
    )

    fig.update_xaxes(title_text="Дата", row=2, col=1)
    fig.update_yaxes(title_text="Капитал ($)", row=1, col=1)
    fig.update_yaxes(title_text="Просадка (%)", row=2, col=1)

    return fig


def create_monthly_heatmap(df):
    """Создает тепловую карту месячной доходности"""
    if df.empty or 'exit_time' not in df.columns:
        return None

    trades = df.copy()
    trades['year'] = trades['exit_time'].dt.year
    trades['month'] = trades['exit_time'].dt.month
    trades['month_name'] = trades['exit_time'].dt.strftime('%b')

    monthly_pnl = trades.groupby(['year', 'month', 'month_name'])['final_pnl'].sum() * 100

    monthly_matrix = monthly_pnl.unstack(level=2)

    all_months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

    monthly_matrix = monthly_matrix.reindex(columns=all_months)

    fig = go.Figure(data=go.Heatmap(
        z=monthly_matrix.values,
        x=monthly_matrix.columns,
        y=monthly_matrix.index,
        colorscale='RdYlGn',
        text=monthly_matrix.round(1).values,
        texttemplate='%{text}%',
        textfont={"size": 10},
        hoverongaps=False,
        hovertemplate='Год: %{y}<br>Месяц: %{x}<br>Доходность: %{z:.2f}%<extra></extra>'
    ))

    fig.update_layout(
        title='Тепловая карта месячной доходности',
        template='plotly_dark',
        height=400,
        xaxis_title="Месяц",
        yaxis_title="Год"
    )

    return fig


def create_trades_distribution(df):
    """Создает график распределения сделок по PnL"""
    if df.empty:
        return None

    fig = go.Figure()

    fig.add_trace(go.Histogram(
        x=df['final_pnl'] * 100,
        nbinsx=50,
        name='Распределение сделок',
        marker_color='skyblue',
        opacity=0.7,
        hovertemplate='Диапазон: %{x}%<br>Количество: %{y}<extra></extra>'
    ))

    fig.add_vline(
        x=0,
        line_dash="dash",
        line_color="white",
        opacity=0.5
    )

    fig.update_layout(
        title='Распределение сделок по PnL',
        template='plotly_dark',
        height=400,
        xaxis_title="PnL (%)",
        yaxis_title="Количество сделок",
        bargap=0.1
    )

    return fig


def create_daily_returns_plot(df):
    """Создает график ежедневной доходности"""
    if df.empty:
        return None

    df['date'] = df['exit_time'].dt.date
    daily_pnl = df.groupby('date')['final_pnl'].sum() * 100

    fig = go.Figure()

    colors = ['red' if pnl < 0 else 'lime' for pnl in daily_pnl]

    fig.add_trace(go.Bar(
        x=daily_pnl.index,
        y=daily_pnl.values,
        name='Дневная доходность',
        marker_color=colors,
        hovertemplate='Дата: %{x}<br>Доходность: %{y:.2f}%<extra></extra>'
    ))

    fig.update_layout(
        title='Ежедневная доходность',
        template='plotly_dark',
        height=400,
        xaxis_title="Дата",
        yaxis_title="Доходность (%)",
        bargap=0.1
    )

    return fig


def print_detailed_statistics(stats, filename, initial_capital=STARTING_CAPITAL):
    """Выводит подробную статистику в консоль"""
    print(f"\n{'=' * 60}")
    print(f"📊 ПОДРОБНАЯ СТАТИСТИКА: {filename}")
    print(f"Начальный капитал: ${initial_capital:,.2f}")
    print(f"{'=' * 60}")

    print(f"\n📈 ОСНОВНЫЕ МЕТРИКИ:")
    print(f"   Всего сделок: {stats.get('total_trades', 0):.0f}")
    print(f"   Профитных сделок: {stats.get('profitable_trades', 0):.0f}")
    print(f"   Убыточных сделок: {stats.get('losing_trades', 0):.0f}")
    print(f"   Win Rate: {stats.get('win_rate', 0):.2f}%")
    print(f"   Фактор прибыли: {stats.get('profit_factor', 0):.2f}")

    print(f"\n💰 ДОХОДНОСТЬ СДЕЛОК:")
    print(f"   Общая доходность: {stats.get('total_pnl_percent', 0):.2f}%")
    print(f"   Средний выигрыш: {stats.get('avg_win_percent', 0):.2f}%")
    print(f"   Средний проигрыш: {stats.get('avg_loss_percent', 0):.2f}%")

    print(f"\n📉 РИСКИ:")
    print(f"   Максимальная просадка: {stats.get('max_drawdown_percent', 0):.2f}%")
    print(f"   Средняя просадка: {stats.get('avg_drawdown_percent', 0):.2f}%")

    if 'final_equity' in stats:
        print(f"\n🏦 КАПИТАЛ:")
        print(f"   Начальный капитал: ${initial_capital:,.2f}")
        print(f"   Конечный капитал: ${stats.get('final_equity', 0):,.2f}")
        print(f"   Общая доходность: {stats.get('total_return_percent', 0):.2f}%")
        print(f"   Максимальный капитал: ${stats.get('max_equity', 0):,.2f}")
        print(f"   Минимальный капитал: ${stats.get('min_equity', 0):,.2f}")
        print(f"   Прибыль в $: ${stats.get('final_equity', 0) - initial_capital:,.2f}")

    if 'sharpe_ratio' in stats:
        print(f"\n📊 РИСК-ДОХОДНОСТЬ:")
        print(f"   Коэффициент Шарпа: {stats.get('sharpe_ratio', 0):.2f}")
        print(f"   Годовая волатильность: {stats.get('volatility_annual', 0):.2f}%")

    if 'exit_type_stats' in stats:
        print(f"\n🎯 СТАТИСТИКА ПО ТИПАМ ВЫХОДА:")
        for exit_type, exit_stat in stats['exit_type_stats'].items():
            print(f"   {exit_type}: {exit_stat['count']} сделок, "
                  f"Win Rate: {exit_stat['win_rate']:.1f}%, "
                  f"Avg PnL: {exit_stat['avg_pnl']:.2f}%")


# =====================================================
# ОСНОВНОЙ СКРИПТ
# =====================================================
def main():
    print("🔍 Поиск CSV файлов с результатами бэктеста...")
    print("=" * 60)
    print(f"📊 Настройки анализа:")
    print(f"   Начальный капитал: ${STARTING_CAPITAL:,.2f}")
    print(f"   Риск на сделку: {RISK_PER_TRADE * 100:.0f}%")
    print("=" * 60)

    csv_files = find_backtest_files()

    if not csv_files:
        return

    for i, csv_file in enumerate(csv_files):
        print(f"\n{'=' * 60}")
        print(f"📂 ОБРАБОТКА ФАЙЛА {i + 1}/{len(csv_files)}: {os.path.basename(csv_file)}")
        print(f"{'=' * 60}")

        df = load_backtest_results(csv_file)

        if df is None or df.empty:
            print(f"⚠️  Пропускаем файл {csv_file} - нет данных или ошибка загрузки")
            continue

        # Рассчитываем кривую капитала
        print(f"\n📈 Расчет кривой капитала (начальный капитал: ${STARTING_CAPITAL:,.2f})...")
        equity_df = calculate_equity_curve_simple(df, STARTING_CAPITAL)

        if equity_df.empty:
            print("⚠️  Не удалось рассчитать кривую капитала")
            continue

        print(f"   Точки кривой капитала: {len(equity_df)}")
        print(f"   Конечный капитал: ${equity_df['equity'].iloc[-1]:,.2f}")

        print("\n📊 Расчет статистики...")
        stats = calculate_statistics(df, equity_df, STARTING_CAPITAL)

        print_detailed_statistics(stats, os.path.basename(csv_file), STARTING_CAPITAL)

        print("\n🎨 Создание графиков...")

        # 1. График кривой капитала и просадки
        fig_equity = create_equity_plot(equity_df, stats, os.path.basename(csv_file))
        if fig_equity:
            fig_equity.show()

        # 2. Тепловая карта месячной доходности
        fig_heatmap = create_monthly_heatmap(df)
        if fig_heatmap:
            fig_heatmap.show()

        # 3. Распределение сделок
        fig_distribution = create_trades_distribution(df)
        if fig_distribution:
            fig_distribution.show()

        # 4. Ежедневная доходность
        fig_daily = create_daily_returns_plot(df)
        if fig_daily:
            fig_daily.show()

        # Сохраняем графики в HTML
        base_name = os.path.splitext(os.path.basename(csv_file))[0]

        if fig_equity:
            fig_equity.write_html(f"{base_name}_equity_curve.html")
            print(f"✅ График капитала сохранен: {base_name}_equity_curve.html")

        if fig_heatmap:
            fig_heatmap.write_html(f"{base_name}_monthly_heatmap.html")
            print(f"✅ Тепловая карта сохранена: {base_name}_monthly_heatmap.html")

        if fig_distribution:
            fig_distribution.write_html(f"{base_name}_trades_distribution.html")
            print(f"✅ Распределение сделок сохранено: {base_name}_trades_distribution.html")

        if fig_daily:
            fig_daily.write_html(f"{base_name}_daily_returns.html")
            print(f"✅ График дневной доходности сохранен: {base_name}_daily_returns.html")

        # Сохраняем сводную статистику в CSV
        summary_stats = {
            'Метрика': [
                'Начальный капитал ($)', 'Риск на сделку (%)',
                'Всего сделок', 'Профитных сделок', 'Убыточных сделок',
                'Win Rate (%)', 'Фактор прибыли', 'Общая доходность сделок (%)',
                'Средний выигрыш (%)', 'Средний проигрыш (%)',
                'Максимальная просадка (%)', 'Конечный капитал ($)',
                'Общая доходность капитала (%)', 'Прибыль ($)',
                'Коэффициент Шарпа', 'Годовая волатильность (%)'
            ],
            'Значение': [
                STARTING_CAPITAL,
                RISK_PER_TRADE * 100,
                stats.get('total_trades', 0),
                stats.get('profitable_trades', 0),
                stats.get('losing_trades', 0),
                stats.get('win_rate', 0),
                stats.get('profit_factor', 0),
                stats.get('total_pnl_percent', 0),
                stats.get('avg_win_percent', 0),
                stats.get('avg_loss_percent', 0),
                stats.get('max_drawdown_percent', 0),
                stats.get('final_equity', 0),
                stats.get('total_return_percent', 0),
                stats.get('final_equity', 0) - STARTING_CAPITAL,
                stats.get('sharpe_ratio', 0),
                stats.get('volatility_annual', 0)
            ]
        }

        summary_df = pd.DataFrame(summary_stats)
        summary_df.to_csv(f"{base_name}_summary.csv", index=False, encoding='utf-8-sig')
        print(f"📋 Сводная статистика сохранена: {base_name}_summary.csv")

        # Также сохраняем кривую капитала в отдельный CSV
        if not equity_df.empty:
            equity_df.to_csv(f"{base_name}_equity_data.csv", index=False)
            print(f"📊 Данные кривой капитала сохранены: {base_name}_equity_data.csv")

    print(f"\n{'=' * 60}")
    print("✅ ОБРАБОТКА ЗАВЕРШЕНА!")
    print(f"{'=' * 60}")
    print(f"\n📁 Файлы сохранены в текущей директории: {os.getcwd()}")
    print(f"📈 Начальный капитал: ${STARTING_CAPITAL:,.2f}")
    print(f"🎯 Риск на сделку: {RISK_PER_TRADE * 100:.0f}%")
    print("\n📋 Созданы файлы для каждого бэктеста:")
    print("   *_equity_curve.html    - График кривой капитала и просадки")
    print("   *_monthly_heatmap.html - Тепловая карта месячной доходности")
    print("   *_trades_distribution.html - Распределение сделок по PnL")
    print("   *_daily_returns.html   - Ежедневная доходность")
    print("   *_summary.csv          - Сводная статистика")
    print("   *_equity_data.csv      - Данные кривой капитала")


# =====================================================
# ЗАПУСК СКРИПТА
# =====================================================
if __name__ == "__main__":
    main()