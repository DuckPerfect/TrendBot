import time
import requests
from flask import Flask, jsonify, send_from_directory, request
from flask_cors import CORS
import os

app = Flask(__name__, static_folder='public')
CORS(app)

# --- CONFIGURATION ---
PORT = 5000
CACHE_TTL = 15  # 15 Seconds Cache (Prevents Ban)
CG_API_KEY ="CG-jowrxCnfifrCbrcKJUuTFBum"

# --- IN-MEMORY CACHE ---
cache = {
    'trends': {'data': None, 'time': 0},
    'global': {'data': None, 'time': 0},
    'gainers': {'data': None, 'time': 0},
    'trending': {'data': None, 'time': 0},
    'fear': {'data': None, 'time': 0}
}

# --- HELPER FUNCTIONS ---
def get_cached_data(key):
    """Returns cached data if valid, else None"""
    entry = cache.get(key)
    if entry and entry['data'] and (time.time() - entry['time'] < CACHE_TTL):
        return entry['data']
    return None

def set_cache(key, data):
    """Saves data to cache"""
    cache[key] = {'data': data, 'time': time.time()}

def fetch_external(url, params=None):
    """Safe fetch with error handling"""
    try:
        headers = {'User-Agent': 'TrendBot/2.2','x-cg-demo-api-key': CG_API_KEY}
        response = requests.get(url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"API Error ({url}): {str(e)}")
        return None

# --- ROUTES ---

@app.route('/')
def serve_index():
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/<path:path>')
def serve_static(path):
    return send_from_directory(app.static_folder, path)

@app.route('/api/health')
def health():
    return jsonify({'status': 'healthy', 'version': '2.2.0 (Python)'})

# 1. Trends Endpoint (Cached)
@app.route('/api/trends')
def get_trends():
    cached = get_cached_data('trends')
    if cached: return jsonify(cached)

    limit = request.args.get('limit', '50')
    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        'vs_currency': 'usd',
        'order': 'market_cap_desc',
        'per_page': limit,
        'page': 1,
        'sparkline': 'false',
        'price_change_percentage': '1h,24h,7d'
    }

    data = fetch_external(url, params)
    if not data:
        return jsonify(cache['trends']['data']) if cache['trends']['data'] else jsonify({'success': False})

    trends = []
    for coin in data:
        trends.append({
            'id': coin.get('id'),
            'name': coin.get('name'),
            'symbol': coin.get('symbol', '').upper(),
            'price': coin.get('current_price', 0),
            'change_24h': coin.get('price_change_percentage_24h', 0),
            'market_cap': coin.get('market_cap', 0),
            'volume_24h': coin.get('total_volume', 0),
            'image': coin.get('image', ''),
            'market_cap_rank': coin.get('market_cap_rank', 0)
        })

    response = {'success': True, 'data': trends}
    set_cache('trends', response)
    return jsonify(response)

# 2. Trending Widget (Cached)
@app.route('/api/trending')
def get_trending():
    cached = get_cached_data('trending')
    if cached: return jsonify(cached)

    data = fetch_external("https://api.coingecko.com/api/v3/search/trending")
    if not data: return jsonify({'success': False})

    trending_coins = []
    for item in data.get('coins', []):
        c = item.get('item', {})
        trending_coins.append({
            'id': c.get('id'),
            'symbol': c.get('symbol'),
            'thumb': c.get('thumb'),
            'market_cap_rank': c.get('market_cap_rank')
        })

    response = {'success': True, 'data': trending_coins}
    set_cache('trending', response)
    return jsonify(response)

# 3. Global Stats (Cached)
@app.route('/api/global')
def get_global():
    cached = get_cached_data('global')
    if cached: return jsonify(cached)

    data = fetch_external("https://api.coingecko.com/api/v3/global")
    if not data: return jsonify({'success': False})

    gd = data.get('data', {})
    response = {
        'success': True,
        'data': {
            'active_cryptocurrencies': gd.get('active_cryptocurrencies'),
            'total_market_cap': gd.get('total_market_cap', {}).get('usd'),
            'total_volume': gd.get('total_volume', {}).get('usd'),
            'market_cap_percentage': gd.get('market_cap_percentage', {})
        }
    }
    set_cache('global', response)
    return jsonify(response)

# 4. Top Gainers (Cached)
@app.route('/api/gainers-losers')
def get_gainers():
    cached = get_cached_data('gainers')
    if cached: return jsonify(cached)

    url = "https://api.coingecko.com/api/v3/coins/markets"
    params = {
        'vs_currency': 'usd',
        'order': 'price_change_percentage_24h_desc',
        'per_page': 10,
        'page': 1,
        'sparkline': 'false'
    }

    data = fetch_external(url, params)
    if not data: return jsonify({'success': False})

    gainers = []
    for coin in data:
        gainers.append({
            'id': coin.get('id'),
            'symbol': coin.get('symbol', '').upper(),
            'change_24h': coin.get('price_change_percentage_24h', 0)
        })

    response = {'success': True, 'data': {'gainers': gainers}}
    set_cache('gainers', response)
    return jsonify(response)

# 5. Chart Data (No Long Cache)
@app.route('/api/chart/<coin_id>')
def get_chart(coin_id):
    days = request.args.get('days', '7')
    url = f"https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"
    params = {'vs_currency': 'usd', 'days': days}

    data = fetch_external(url, params)
    if not data: return jsonify({'success': False, 'error': 'Chart unavailable'}), 500

    prices = [{'timestamp': p[0], 'price': p[1]} for p in data.get('prices', [])]
    volumes = [{'timestamp': v[0], 'volume': v[1]} for v in data.get('total_volumes', [])]

    return jsonify({'success': True, 'data': {'prices': prices, 'volumes': volumes}})

# 6. Fear & Greed
@app.route('/api/fear-greed')
def get_fear_greed():
    cached = get_cached_data('fear')
    if cached: return jsonify(cached)

    data = fetch_external("https://api.alternative.me/fng/")
    if not data: return jsonify({'success': True, 'data': {'value': 50, 'value_classification': 'Neutral'}})

    result = {'success': True, 'data': data['data'][0]}
    set_cache('fear', result)
    return jsonify(result)

# 7. Search Endpoint
@app.route('/api/search')
def search_crypto():
    query = request.args.get('q', '')
    if not query: return jsonify({'success': False})

    data = fetch_external("https://api.coingecko.com/api/v3/search", {'query': query})
    if not data: return jsonify({'success': False})

    results = []
    for coin in data.get('coins', [])[:10]:
        results.append({
            'id': coin.get('id'),
            'name': coin.get('name'),
            'symbol': coin.get('symbol', '').upper(),
            'thumb': coin.get('thumb', '')
        })
    
    return jsonify({'success': True, 'data': results})

if __name__ == '__main__':
    print(f"🚀 TrendBot Python Server running on http://localhost:{PORT}")
    app.run(host='0.0.0.0', port=PORT, debug=True)
