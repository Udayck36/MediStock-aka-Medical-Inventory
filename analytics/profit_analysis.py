def calculate_profit_summary(sales_service):
    sales = sales_service.get_all_sales()
    revenue = sum(float(sale["total_amount"]) for sale in sales)
    cost = sum(float(sale["total_cost"]) for sale in sales)
    profit = sum(float(sale["total_profit"]) for sale in sales)
    margin = (profit / revenue * 100) if revenue else 0.0
    return {
        "revenue": revenue,
        "cost": cost,
        "profit": profit,
        "profit_margin": margin,
    }