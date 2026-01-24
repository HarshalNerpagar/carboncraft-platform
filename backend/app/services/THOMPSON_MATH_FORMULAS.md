# Thompson Sampling - Mathematical Formulas Reference

## Core Distributions

### Beta Distribution

The Beta distribution models the probability (θ) that a variant will convert:

```
PDF: f(θ|α,β) = [Γ(α+β) / (Γ(α)Γ(β))] × θ^(α-1) × (1-θ)^(β-1)

where:
  θ ∈ [0, 1]  (conversion probability)
  α > 0        (successes + prior)
  β > 0        (failures + prior)
  Γ(x)         (gamma function)
```

**Parameters:**
- α (alpha) = number of successes + 1
- β (beta) = number of failures + 1

**Properties:**

1. **Mean (Expected Value):**
   ```
   E[θ] = α / (α + β)
   ```

2. **Variance:**
   ```
   Var[θ] = (α × β) / [(α + β)² × (α + β + 1)]
   ```

3. **Standard Deviation:**
   ```
   σ = √Var[θ]
   ```

4. **Mode (Peak):**
   ```
   Mode = (α - 1) / (α + β - 2)  for α,β > 1
   ```

### Gamma Distribution

Used internally to generate Beta samples:

```
PDF: f(x|k,θ) = (1/[Γ(k)θ^k]) × x^(k-1) × e^(-x/θ)

where:
  k > 0   (shape parameter)
  θ > 0   (scale parameter)
```

**Relationship to Beta:**
```
If X ~ Gamma(α, 1) and Y ~ Gamma(β, 1), then:
Z = X / (X + Y) ~ Beta(α, β)
```

---

## Bayesian Inference

### Prior Distribution

Before observing any data, we start with a **uniform prior**:

```
Prior: Beta(1, 1) = Uniform(0, 1)

This represents complete ignorance about the conversion rate.
```

### Likelihood Function

For a single observation (conversion or not):

```
p(success | θ) = θ
p(failure | θ) = 1 - θ
```

### Posterior Distribution

After observing k successes in n trials:

```
Posterior = Beta(α_prior + k, β_prior + (n - k))

For uniform prior Beta(1, 1):
Posterior = Beta(1 + k, 1 + (n - k))
```

**Bayesian Update Rule:**

```
α_new = α_old + 1    (after success)
β_new = β_old

α_new = α_old        (after failure)
β_new = β_old + 1
```

**For partial rewards r ∈ [0, 1]:**

```
α_new = α_old + r
β_new = β_old + (1 - r)
```

### Posterior Predictive

Probability of next success given observed data:

```
p(next success | data) = E[θ | data] = α / (α + β)
```

---

## Thompson Sampling Algorithm

### Selection Step

For each variant i:

```
1. Sample: θᵢ ~ Beta(αᵢ, βᵢ)
2. Select: i* = argmax(θᵢ)
```

Intuitively:
- Variants with high mean (α/(α+β)) are sampled higher on average
- Variants with high uncertainty (large variance) have more spread
- Optimal balance between exploitation (use best) and exploration (try uncertain)

### Update Step

After observing outcome for selected variant i*:

```
If success:
  αᵢ* ← αᵢ* + 1

If failure:
  βᵢ* ← βᵢ* + 1
```

### Regret Analysis

**Regret at time T:**
```
R(T) = Σₜ₌₁ᵀ [θ* - θₐₜ]

where:
  θ* = best variant's true conversion rate
  θₐₜ = selected variant's true conversion rate at time t
```

**Expected Regret:**
```
E[R(T)] = O(log T)

This is asymptotically optimal (no algorithm can do better).
```

---

## Confidence Intervals

### Normal Approximation (Large Samples)

For large α and β, Beta(α, β) ≈ Normal(μ, σ²):

```
μ = α / (α + β)
σ² = (α × β) / [(α + β)² × (α + β + 1)]
```

**95% Confidence Interval:**
```
CI = [μ - 1.96σ, μ + 1.96σ]
```

### Exact Quantiles

For exact confidence intervals, use Beta distribution quantiles:

```
Lower = Beta_quantile(0.025, α, β)
Upper = Beta_quantile(0.975, α, β)
```

Our implementation uses normal approximation (faster, accurate for n > 30).

---

## Winner Detection

### Probability of Being Best

For variant A to beat variant B:

```
P(A > B) = P(θₐ > θᵦ)

Monte Carlo estimate:
  1. Sample θₐ ~ Beta(αₐ, βₐ)
  2. Sample θᵦ ~ Beta(αᵦ, βᵦ)
  3. Count wins: I(θₐ > θᵦ)
  4. Repeat N times
  5. P(A > B) ≈ (# wins) / N
```

### Confidence Threshold

Declare winner when:

```
P(A > B) ≥ 0.95  (95% confidence)
```

### Minimum Sample Criterion

Also require minimum observations to avoid premature decisions:

```
min(nₐ, nᵦ) ≥ 30

where nᵢ = number of conversations for variant i
```

---

## Partial Rewards (RLVR Extension)

### Standard Binary Reward

```
r = 1  if conversion
r = 0  if no conversion
```

### Partial Reward Function

```
r ∈ [0, 1]  (continuous reward)

Examples:
  r = 0.2  if customer engaged (5+ messages)
  r = 0.5  if customer asked about pricing
  r = 0.7  if customer showed high interest
  r = 1.0  if customer converted
```

### Bayesian Update with Partial Rewards

```
α_new = α_old + r
β_new = β_old + (1 - r)

Expected conversion rate:
E[θ] = α / (α + β)
     ≈ (Σ rewards) / (# observations)
```

---

## Comparative Analysis

### Thompson Sampling vs. Other Methods

**1. Random Selection:**
```
Regret: O(T)  (linear growth)
Each variant selected equally: P(select variant i) = 1/K
```

**2. ε-Greedy:**
```
Regret: O(T)  (linear growth)
P(explore) = ε
P(exploit best) = 1 - ε

Requires manual tuning of ε.
```

**3. Upper Confidence Bound (UCB):**
```
Regret: O(log T)  (logarithmic growth)

Select variant with highest:
UCBᵢ = μᵢ + √(2 log T / nᵢ)

where:
  μᵢ = empirical mean
  nᵢ = observations for variant i
  T = total trials
```

**4. Thompson Sampling:**
```
Regret: O(log T)  (logarithmic growth)

Advantages over UCB:
  ✓ No hyperparameters to tune
  ✓ Handles delayed rewards naturally
  ✓ Extends to complex contexts easily
  ✓ Better empirical performance
```

---

## Numerical Stability

### Avoiding Overflow in Gamma Function

For large α or β, use log-space:

```
log Beta(α, β) = log Γ(α) + log Γ(β) - log Γ(α + β)
```

Our implementation uses gamma sampling (no direct Γ evaluation).

### Handling Small Probabilities

When θ → 0 or θ → 1:

```
Use log probabilities:
  log p(θ) = (α-1)log(θ) + (β-1)log(1-θ) + const
```

Our sampling method is numerically stable for all valid α, β > 0.

---

## Convergence Guarantees

### Asymptotic Optimality

As T → ∞:

```
lim_{T→∞} E[R(T)] / log T = C

where C is a constant depending on the gap between variants.
```

### Concentration Inequality

With high probability:

```
|θ̂ - θ*| ≤ √(log T / n)

where:
  θ̂ = posterior mean
  θ* = true conversion rate
  n = samples for this variant
```

### Sample Complexity

To distinguish variants with gap Δ = |θ₁ - θ₂|:

```
Expected samples: O(1/Δ² × log(1/δ))

where δ = error probability
```

---

## Practical Formulas

### Sample Size Estimation

To detect Δ = 0.05 difference (e.g., 20% vs 25%) with 95% confidence:

```
n ≥ 2 × (1.96)² × p(1-p) / Δ²

For p ≈ 0.2 and Δ = 0.05:
n ≥ 2 × 3.84 × 0.2 × 0.8 / 0.0025
n ≥ 492 per variant
```

### Early Stopping Check

Check for winner when:

```
1. min(n₁, n₂) ≥ 30  (minimum samples)
2. P(better | data) ≥ 0.95  (high confidence)
3. |θ̂₁ - θ̂₂| ≥ 0.01  (meaningful difference)
```

### Expected Time to Winner

For conversion rates θ₁ and θ₂:

```
E[T_winner] ≈ K × log(1/ε) / KL(θ₁ || θ₂)

where:
  K = number of variants
  ε = error probability
  KL = Kullback-Leibler divergence
```

---

## Example Calculations

### Example 1: After 100 Trials

Variant A: 20 conversions, 80 non-conversions
```
α = 1 + 20 = 21
β = 1 + 80 = 81

Mean: 21 / (21 + 81) = 0.206 (20.6%)
Variance: (21 × 81) / [(102)² × 103] = 0.00158
Std: √0.00158 = 0.040 (4.0%)

95% CI: [0.206 - 1.96×0.040, 0.206 + 1.96×0.040]
       = [0.128, 0.284]
       = [12.8%, 28.4%]
```

### Example 2: Comparing Two Variants

Variant A: α=21, β=81 (20.6% conversion)
Variant B: α=31, β=71 (30.4% conversion)

```
P(B > A) ≈ 0.98  (98% confidence that B is better)

Since 0.98 > 0.95 and both have n > 30:
→ Declare B as winner
```

### Example 3: Partial Reward

Customer engaged but didn't convert (reward = 0.6):
```
Before: α = 15, β = 35
After:  α = 15 + 0.6 = 15.6
        β = 35 + 0.4 = 35.6

New mean: 15.6 / (15.6 + 35.6) = 0.305 (30.5%)
```

---

## Implementation Notes

### Gamma Sampling (Marsaglia & Tsang Method)

For shape k ≥ 1:

```
d = k - 1/3
c = 1 / √(9d)

Repeat:
  1. Sample x ~ Normal(0, 1)
  2. Set v = (1 + cx)³
  3. Sample u ~ Uniform(0, 1)
  4. Accept if: log(u) < 0.5x² + d(1 - v + log(v))
  5. Return: d × v
```

For shape k < 1:

```
Gamma(k) = Gamma(k+1) × U^(1/k)

where U ~ Uniform(0, 1)
```

### Beta Sampling from Gamma

```
X ~ Gamma(α, 1)
Y ~ Gamma(β, 1)

Beta sample: Z = X / (X + Y)
```

This is numerically stable and efficient.

---

## References

### Foundational Papers

1. **Thompson (1933)**
   - "On the likelihood that one unknown probability exceeds another in view of the evidence of two samples"
   - Biometrika 25(3-4): 285-294

2. **Agrawal & Goyal (2012)**
   - "Analysis of Thompson Sampling for the Multi-armed Bandit Problem"
   - Conference on Learning Theory (COLT)

3. **Chapelle & Li (2011)**
   - "An Empirical Evaluation of Thompson Sampling"
   - Neural Information Processing Systems (NIPS)

### Statistical Methods

4. **Marsaglia & Tsang (2000)**
   - "A Simple Method for Generating Gamma Variables"
   - ACM Transactions on Mathematical Software 26(3): 363-372

5. **Gelman et al. (2013)**
   - "Bayesian Data Analysis" (3rd edition)
   - Chapman & Hall/CRC

---

**All formulas implemented in:** `backend/app/services/thompson_sampler.py`
**Verification tests in:** `backend/app/services/test_thompson_sampler.py`
