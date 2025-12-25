"""
Advanced analysis of simulation results
"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
import networkx as nx


def _safe_rolling(vals, window=10):
    return pd.Series(vals).fillna(0).rolling(window=window, min_periods=1).mean().values

def analyze_emergence_patterns(model_data):
    """Analyze emergent patterns in the simulation"""
    
    # 1. Detect phase transitions
    war_rate = pd.Series(model_data['War_Count']).fillna(0).rolling(window=10, min_periods=1).mean()
    changes = np.diff(war_rate.values)
    rel_changes = changes / (war_rate.values[:-1] + 1e-9)

    # Find significant relative changes (phase transitions)
    threshold = 0.5  # 50% relative change in war rate
    phase_transitions = np.where(np.abs(rel_changes) > threshold)[0] + 1
    
    # 2. Calculate correlation matrix
    correlation_matrix = model_data.corr()
    
    # 3. Perform regression: What predicts power concentration?
    # Using Gini as dependent variable
    predictors = ['Alliance_Density', 'Avg_Trust', 'Strategic_Diversity']
    
    results = {
        'phase_transitions': phase_transitions,
        'correlation_matrix': correlation_matrix,
        'gini_predictors': {}
    }
    
    print("Emergent Patterns Analysis:")
    print(f"Phase transitions detected at steps: {phase_transitions}")
    print("\nKey Correlations:")
    if 'Power_Gini' in correlation_matrix.index:
        print(correlation_matrix.loc['Power_Gini'].sort_values(ascending=False))
    else:
        print(correlation_matrix.head())

    # Simple OLS fit of Power_Gini on available predictors
    try:
        X = model_data[predictors].fillna(0).values
        y = model_data['Power_Gini'].fillna(method='ffill').values
        if X.shape[0] == y.shape[0] and X.shape[0] > 0:
            X_design = np.column_stack([np.ones(len(X)), X])
            coefs, *_ = np.linalg.lstsq(X_design, y, rcond=None)
            results['gini_predictors'] = dict(zip(['intercept'] + predictors, coefs.tolist()))
    except Exception:
        pass
    
    return results

def analyze_strategy_effectiveness(agent_data):
    """Analyze which strategies were most effective"""
    
    # Group by strategy and calculate average power gain
    strategy_stats = agent_data.groupby('Current_Strategy')['Power'].agg([
        'mean', 'std', 'count'
    ])
    
    # Calculate power growth rate per agent (robust to index structure)
    df = agent_data.copy()
    try:
        if hasattr(df.index, 'nlevels') and df.index.nlevels > 1:
            df['Power_Growth'] = df.groupby(level=1)['Power'].pct_change()
        else:
            df['Power_Growth'] = df.groupby(df.index)['Power'].pct_change()
    except Exception:
        df['Power_Growth'] = df['Power'].pct_change()

    strategy_growth = df.groupby('Current_Strategy')['Power_Growth'].mean()
    
    return {
        'strategy_stats': strategy_stats,
        'strategy_growth': strategy_growth
    }

def network_evolution_analysis(model):
    """Analyze how the alliance network evolved"""
    
    # Calculate network metrics over time
    # This would require storing network snapshots during simulation
    # For now, analyze final network
    
    centrality = nx.degree_centrality(model.alliance_network)
    betweenness = nx.betweenness_centrality(model.alliance_network)
    
    # Community detection
    from networkx.algorithms.community import greedy_modularity_communities
    communities = list(greedy_modularity_communities(model.alliance_network))
    
    return {
        'degree_centrality': centrality,
        'betweenness_centrality': betweenness,
        'communities': communities,
        'modularity': nx.algorithms.community.modularity(
            model.alliance_network, communities
        )
    }

def statistical_significance_test(model_data, baseline_data=None):
    """Test if results are statistically significant"""
    
    # Example: Test if war frequency is different from random
    # Generate random baseline if not provided
    if baseline_data is None:
        baseline_data = pd.DataFrame({
            'War_Count': np.random.poisson(lam=2, size=len(model_data))
        })
    
    # Kolmogorov-Smirnov test
    ks_stat, ks_p = stats.ks_2samp(
        model_data['War_Count'], 
        baseline_data['War_Count']
    )
    
    # T-test for means
    t_stat, t_p = stats.ttest_ind(
        model_data['War_Count'],
        baseline_data['War_Count']
    )
    
    return {
        'ks_test': {'statistic': ks_stat, 'p_value': ks_p},
        't_test': {'statistic': t_stat, 'p_value': t_p},
        'conclusion': 'Results are significant' if ks_p < 0.05 else 'Not significant'
    }


def answer_research_questions(model, model_data, agent_data):
    """Return a small dictionary answering common runner questions."""
    stability = {}
    if len(model_data) > 0:
        stability['final_gini'] = float(model_data['Power_Gini'].iloc[-1])
        stability['final_wars'] = int(model_data['War_Count'].iloc[-1])
    else:
        stability['final_gini'] = None
        stability['final_wars'] = None

    # Dominant strategies at last step
    try:
        last_step = agent_data.index.get_level_values(0).max()
        last_agents = agent_data.xs(last_step, level=0)
        dominant = last_agents['Current_Strategy'].value_counts().to_dict()
    except Exception:
        dominant = {}

    return {
        'System Stability': stability,
        'Dominant Strategies': dominant
    }


def generate_paper_insights(model, model_df, comparative):
    """Print and return quick insights used by the runner script."""
    insights = {}
    if len(model_df) > 0:
        insights['final_gini'] = float(model_df['Power_Gini'].iloc[-1])
        insights['final_trust'] = float(model_df['Avg_Trust'].iloc[-1])
    else:
        insights['final_gini'] = None
        insights['final_trust'] = None

    insights['comparative'] = comparative
    print("\nPAPER INSIGHTS:")
    for k, v in insights.items():
        print(f" - {k}: {v}")
    return insights