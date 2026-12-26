"""Transparent hypothetical enterprise business-case calculator; no pricing data fetched."""
import argparse,json,math

def estimate(queries_per_month,minutes_saved,labor_cost_per_hour,adoption,baseline_calls,optimized_calls,cost_per_call,annual_license,annual_infrastructure,onboarding):
    vals=[queries_per_month,minutes_saved,labor_cost_per_hour,adoption,baseline_calls,optimized_calls,cost_per_call,annual_license,annual_infrastructure,onboarding]
    if any(not math.isfinite(x) or x<0 for x in vals) or not 0<=adoption<=1:raise ValueError("non-negative finite assumptions and adoption in [0,1] required")
    labor=queries_per_month*12*adoption*minutes_saved/60*labor_cost_per_hour
    api=(baseline_calls-optimized_calls)*queries_per_month*12*adoption*cost_per_call
    value=labor+api;recurring=annual_license+annual_infrastructure;first=recurring+onboarding
    net=value-first;monthly_net=(value-recurring)/12
    return {"annual_labor_capacity_value_usd":round(labor,2),"annual_generation_cost_delta_usd":round(api,2),"annual_gross_estimated_value_usd":round(value,2),"year_one_cost_usd":round(first,2),"year_one_net_estimated_value_usd":round(net,2),"illustrative_year_one_roi_pct":round(100*net/first,2) if first else None,"illustrative_onboarding_payback_months":round(onboarding/monthly_net,2) if monthly_net>0 else None,"note":"Hypothetical input assumptions, not measured savings, valuation or a price guarantee. Labor capacity is not necessarily cash savings."}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    args={"queries-per-month":20000,"minutes-saved":3,"labor-cost-per-hour":50,"adoption":.6,"baseline-calls":1,"optimized-calls":.35,"cost-per-call":.02,"annual-license":60000,"annual-infrastructure":24000,"onboarding":15000}
    for name,default in args.items():p.add_argument("--"+name,type=float,default=default)
    a=p.parse_args();print(json.dumps(estimate(**vars(a)),indent=2))
if __name__=="__main__":main()
