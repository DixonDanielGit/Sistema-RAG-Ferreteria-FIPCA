import sys; sys.path.insert(0, '.')
from app.services.etl_service import _extraer
import re

with open('CATÁLOGOS/HIERROS/ABREU.pdf', 'rb') as f:
    data = f.read()
prods, errs, dets = _extraer('ABREU.pdf', data)

# Check 1: No product with '22,20' in name (the page number bug)
bad_double = [p for p in prods if '22,20' in p.get('nombre','') or '22.20' in p.get('nombre','')]
print(f'Products with merged 22,20 price: {len(bad_double)}')

# Check 2: No fake section-header products
bad_section = [p for p in prods if p.get('nombre','').strip() == 'TUBO REDONDO HP']
print(f'Fake section-header products: {len(bad_section)}')
for p in bad_section:
    print(f'  name="{p["nombre"]}" price={p["precio"]}')

# Check 3: Verify the affected product has correct price and name
for p in prods:
    n = p.get('nombre','')
    if '2 1/2 X 1 1/2' in n and 'CAL 1' in n:
        print(f'Fixed product: name="{n}" price={p["precio"]}')

# Check 4: Products ending with price pattern in name
bad_names = []
for p in prods:
    n = p.get('nombre','')
    tokens = n.split()
    if tokens and re.search(r'\d+[,.]\d{2}$', n):
        # Check if this is the real price (would mean price was merged into name)
        stored_price = p.get('precio','')
        last_token = tokens[-1].replace(',', '.')
        try:
            lt_val = float(last_token)
            sp_val = float(stored_price) if stored_price else 0
            if lt_val != sp_val:
                bad_names.append((p['codigo'], n, p['precio'], last_token))
        except ValueError:
            pass

print(f'\nProducts with price in name DIFFERENT from stored price: {len(bad_names)}')
for c, n, pr, lt in bad_names:
    print(f'  [{c}] name="{n[:90]}" | stored={pr} | last_token={lt}')

print(f'\nTotal ABREU products: {len(prods)}')