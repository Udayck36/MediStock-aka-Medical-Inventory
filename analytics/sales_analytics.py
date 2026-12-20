def summarize_sales(sales_service):
    sales = sales_service.get_all_sales()
    return {
        "sale_count": len(sales),
        "revenue": sum(float(sale["total_amount"]) for sale in sales),
        "cost": sum(float(sale["total_cost"]) for sale in sales),
        "profit": sum(float(sale["total_profit"]) for sale in sales),
        "cash_sales": sum(float(sale["total_amount"]) for sale in sales if sale["payment_type"] == "cash"),
        "credit_sales": sum(float(sale["total_amount"]) for sale in sales if sale["payment_type"] == "credit"),
    }