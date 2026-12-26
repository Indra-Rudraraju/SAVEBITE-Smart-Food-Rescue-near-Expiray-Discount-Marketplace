import re

FIELD = r'name="{}"[^>]*value="([^"]*)"'


def checkout_form(client, **changes):
    """Open checkout and return the form exactly as a browser would send it."""
    page = client.get("/checkout").get_data(as_text=True)
    data = {name: re.search(FIELD.format(name), page).group(1)
            for name in ("checkout_token", "fingerprint")}
    data.update(contact_name="Test Buyer", contact_phone="9876543210", delivery_address="",
                payment_method="cash_on_pickup", sandbox_result="approve")
    data.update(changes)
    return data


def add(client, batch_id, quantity=1):
    return client.post("/cart/add", data={"batch_id": batch_id, "quantity": quantity},
                       headers={"X-Requested-With": "fetch"})


def buy(client, batch_id, quantity=1, **changes):
    assert add(client, batch_id, quantity).status_code == 200
    return client.post("/checkout", data=checkout_form(client, **changes))
