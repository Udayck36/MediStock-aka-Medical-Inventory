def summarize_inventory(inventory_service):
    inventory = inventory_service.get_all_inventory()
    return {
        "medicine_count": len(inventory),
        "available_units": sum(item["available_stock"] for item in inventory),
        "total_units": sum(item["total_stock"] for item in inventory),
        "low_stock_count": len(inventory_service.get_low_stock_medicines()),
        "out_of_stock_count": len(inventory_service.get_out_of_stock_medicines()),
    }