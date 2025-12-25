"""
Main script to run all experiments
"""

from kautilya_mandala import run_simulation, run_comparative_simulation
from analyse_res import analyze_emergence_patterns, answer_research_questions, generate_paper_insights

def main():
    print("Kautilya Mandala Research Project")
    print("="*50)
    
    # 1. Run baseline simulation
    print("\n1. Baseline Simulation")
    model, model_data, agent_data = run_simulation(steps=200)
    
    # 2. Analyze results
    print("\n2. Analyzing Results...")
    emergence = analyze_emergence_patterns(model_data)
    research_answers = answer_research_questions(model, model_data, agent_data)
    
    # 3. Print key findings
    print("\n3. KEY FINDINGS:")
    for q, answer in research_answers.items():
        print(f"\n{q}:")
        for key, value in answer.items():
            print(f"  {key}: {value}")
    
    # 4. Run comparative analysis
    print("\n4. Comparative Analysis...")
    comparative = run_comparative_simulation()
    
    # 5. Generate insights for paper
    generate_paper_insights(model, model_data, comparative)

if __name__ == "__main__":
    main()