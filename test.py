"""
Quick test to verify fixes
"""

from kautilya_mandala_fixed import run_fixed_simulation

print("Testing Fixed Simulation...")
print("-" * 50)

model, df = run_fixed_simulation(steps=50, save_plots=False)

# Basic validation
assert df['gini'].min() >= 0, "Gini should be non-negative"
assert df['gini'].max() <= 1, "Gini should be ≤ 1"
assert df['trust'].min() >= 0, "Trust should be non-negative"
assert df['trust'].max() <= 1, "Trust should be ≤ 1"

print("\nValidation passed!")
print(f"Gini range: [{df['gini'].min():.3f}, {df['gini'].max():.3f}]")
print(f"Trust range: [{df['trust'].min():.3f}, {df['trust'].max():.3f}]")
print(f"Final alliance density: {model.alliance_density():.3f}")

# Check strategy diversity
strategies = []
for agent in model.schedule.agents:
    if agent.current_upaya:
        strategies.append(agent.current_upaya.value)

from collections import Counter
strategy_counts = Counter(strategies)
print(f"\nStrategy distribution: {dict(strategy_counts)}")