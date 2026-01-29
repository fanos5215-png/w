"""
INSTITUTIONAL-GRADE BITCOIN TRADING BOT
Advanced Market Microstructure Analysis System
Focus: Liquidity, Order Flow Imbalance, Smart Money Concepts
Author: Professional Trading System
"""

import asyncio
import json
import os
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import numpy as np
import pandas as pd
import requests
from collections import deque
import logging
import warnings

warnings.filterwarnings('ignore', category=FutureWarning)

import telegram
from telegram.ext import Application

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============================================================================
# CONFIGURATION
# ============================================================================

class Config:
    BINANCE_BASE_URL = 'https://api.binance.com/api'
    
    TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN', '8264722581:AAH81iN9_69IFKZnvbrqU0dwOtVfCfwmiIg')
    TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '6767522927')
    
    SYMBOL = 'BTCUSDT'
    TIMEFRAME = '15m'
    ANALYSIS_INTERVAL = 180
    
    # INSTITUTIONAL PARAMETERS
    MIN_ORDER_FLOW_IMBALANCE = 0.65
    MIN_LIQUIDITY_SCORE = 0.70
    MIN_SMART_MONEY_SCORE = 0.65
    MIN_CONFIDENCE = 0.70
    
    SIGNAL_COOLDOWN = 120
    MAX_SIGNALS_PER_DAY = 6


# ============================================================================
# PUBLIC API CLIENT
# ============================================================================

class PublicAPIClient:
    def __init__(self):
        self.base_url = Config.BINANCE_BASE_URL
        self.session = requests.Session()
    
    def get_klines(self, symbol: str, interval: str, limit: int = 100) -> List:
        try:
            url = f"{self.base_url}/v3/klines"
            params = {'symbol': symbol, 'interval': interval, 'limit': limit}
            response = self.session.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching klines: {e}")
            return []
    
    def get_order_book(self, symbol: str, limit: int = 100) -> Dict:
        try:
            url = f"{self.base_url}/v3/depth"
            params = {'symbol': symbol, 'limit': limit}
            response = self.session.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching order book: {e}")
            return {'bids': [], 'asks': []}
    
    def get_trades(self, symbol: str, limit: int = 1000) -> List:
        try:
            url = f"{self.base_url}/v3/trades"
            params = {'symbol': symbol, 'limit': limit}
            response = self.session.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching trades: {e}")
            return []
    
    def get_agg_trades(self, symbol: str, limit: int = 1000) -> List:
        try:
            url = f"{self.base_url}/v3/aggTrades"
            params = {'symbol': symbol, 'limit': limit}
            response = self.session.get(url, params=params)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching agg trades: {e}")
            return []
    
    def get_current_price(self, symbol: str) -> float:
        try:
            url = f"{self.base_url}/v3/ticker/price"
            params = {'symbol': symbol}
            response = self.session.get(url, params=params)
            response.raise_for_status()
            return float(response.json()['price'])
        except Exception as e:
            logger.error(f"Error fetching price: {e}")
            return 0.0


# ============================================================================
# INSTITUTIONAL ORDER FLOW ANALYZER
# ============================================================================

class OrderFlowAnalyzer:
    """Analyzes institutional order flow and imbalances"""
    
    def __init__(self, api_client: PublicAPIClient, symbol: str):
        self.api_client = api_client
        self.symbol = symbol
        self.flow_history = deque(maxlen=100)
    
    def analyze_order_flow_imbalance(self) -> Dict:
        """
        DESCRIPTION: Detects order flow imbalance - when buy/sell pressure is heavily skewed
        INSTITUTIONAL CONCEPT: Smart money often creates imbalances before major moves
        """
        try:
            depth = self.api_client.get_order_book(symbol=self.symbol, limit=100)
            
            if not depth.get('bids') or not depth.get('asks'):
                return self._empty_flow()
            
            # Calculate weighted order book pressure
            bids = np.array([[float(b[0]), float(b[1])] for b in depth['bids'][:50]])
            asks = np.array([[float(a[0]), float(a[1])] for a in depth['asks'][:50]])
            
            current_price = (bids[0][0] + asks[0][0]) / 2
            
            # Weight by distance from price (closer orders = more important)
            bid_weights = 1 / (1 + np.abs(bids[:, 0] - current_price) / current_price)
            ask_weights = 1 / (1 + np.abs(asks[:, 0] - current_price) / current_price)
            
            weighted_bid_volume = np.sum(bids[:, 1] * bid_weights)
            weighted_ask_volume = np.sum(asks[:, 1] * ask_weights)
            
            total_volume = weighted_bid_volume + weighted_ask_volume
            imbalance_ratio = weighted_bid_volume / total_volume if total_volume > 0 else 0.5
            
            # Calculate depth analysis
            bid_depth_1pct = np.sum(bids[bids[:, 0] > current_price * 0.99][:, 1])
            ask_depth_1pct = np.sum(asks[asks[:, 0] < current_price * 1.01][:, 1])
            
            # Spread analysis
            spread_bps = ((asks[0][0] - bids[0][0]) / current_price) * 10000
            
            # Imbalance signal
            if imbalance_ratio > 0.65:
                signal = 'STRONG_BUY_PRESSURE'
                confidence = (imbalance_ratio - 0.5) * 2
            elif imbalance_ratio < 0.35:
                signal = 'STRONG_SELL_PRESSURE'
                confidence = (0.5 - imbalance_ratio) * 2
            else:
                signal = 'BALANCED'
                confidence = 0.5
            
            result = {
                'imbalance_ratio': float(imbalance_ratio),
                'signal': signal,
                'confidence': float(confidence),
                'weighted_bid_volume': float(weighted_bid_volume),
                'weighted_ask_volume': float(weighted_ask_volume),
                'bid_depth_1pct': float(bid_depth_1pct),
                'ask_depth_1pct': float(ask_depth_1pct),
                'spread_bps': float(spread_bps),
                'liquidity_score': float(min(bid_depth_1pct, ask_depth_1pct) / max(bid_depth_1pct, ask_depth_1pct, 1))
            }
            
            self.flow_history.append(result)
            return result
            
        except Exception as e:
            logger.error(f"Order flow analysis error: {e}")
            return self._empty_flow()
    
    def detect_large_orders(self) -> Dict:
        """
        DESCRIPTION: Identifies large institutional orders (whales)
        INSTITUTIONAL CONCEPT: Big players move markets - track their footprints
        """
        try:
            trades = self.api_client.get_agg_trades(symbol=self.symbol, limit=1000)
            
            if not trades:
                return {'large_orders_detected': False, 'whale_activity': 'NONE'}
            
            volumes = np.array([float(t['q']) for t in trades])
            prices = np.array([float(t['p']) for t in trades])
            is_buyer_maker = np.array([t['m'] for t in trades])
            
            # Define large order threshold (top 5%)
            large_threshold = np.percentile(volumes, 95)
            large_orders = volumes[volumes > large_threshold]
            
            if len(large_orders) == 0:
                return {'large_orders_detected': False, 'whale_activity': 'NONE'}
            
            # Analyze direction of large orders
            large_buy_volume = np.sum(volumes[(volumes > large_threshold) & (~is_buyer_maker)])
            large_sell_volume = np.sum(volumes[(volumes > large_threshold) & is_buyer_maker])
            
            whale_bias = large_buy_volume / (large_buy_volume + large_sell_volume) if (large_buy_volume + large_sell_volume) > 0 else 0.5
            
            if whale_bias > 0.6:
                whale_signal = 'WHALE_ACCUMULATION'
            elif whale_bias < 0.4:
                whale_signal = 'WHALE_DISTRIBUTION'
            else:
                whale_signal = 'WHALE_NEUTRAL'
            
            return {
                'large_orders_detected': True,
                'whale_activity': whale_signal,
                'whale_bias': float(whale_bias),
                'large_buy_volume': float(large_buy_volume),
                'large_sell_volume': float(large_sell_volume),
                'avg_large_order_size': float(np.mean(large_orders))
            }
            
        except Exception as e:
            logger.error(f"Large order detection error: {e}")
            return {'large_orders_detected': False, 'whale_activity': 'NONE'}
    
    def calculate_cvd(self) -> Dict:
        """
        DESCRIPTION: Cumulative Volume Delta - tracks net buying/selling pressure
        INSTITUTIONAL CONCEPT: Persistent CVD trends reveal institutional positioning
        """
        try:
            trades = self.api_client.get_agg_trades(symbol=self.symbol, limit=1000)
            
            if not trades:
                return {'cvd': 0, 'cvd_trend': 'NEUTRAL'}
            
            # Calculate delta for each trade
            deltas = []
            for trade in trades:
                volume = float(trade['q'])
                delta = volume if not trade['m'] else -volume  # Buyer maker = sell
                deltas.append(delta)
            
            cvd = np.cumsum(deltas)
            cvd_current = cvd[-1]
            
            # Analyze CVD trend
            cvd_sma_20 = np.mean(cvd[-20:]) if len(cvd) >= 20 else cvd_current
            cvd_sma_50 = np.mean(cvd[-50:]) if len(cvd) >= 50 else cvd_current
            
            if cvd_sma_20 > cvd_sma_50 and cvd_current > cvd_sma_20:
                cvd_trend = 'STRONG_BULLISH'
                trend_strength = min((cvd_current - cvd_sma_50) / abs(cvd_sma_50) if cvd_sma_50 != 0 else 1, 1)
            elif cvd_sma_20 < cvd_sma_50 and cvd_current < cvd_sma_20:
                cvd_trend = 'STRONG_BEARISH'
                trend_strength = min((cvd_sma_50 - cvd_current) / abs(cvd_sma_50) if cvd_sma_50 != 0 else 1, 1)
            else:
                cvd_trend = 'NEUTRAL'
                trend_strength = 0.5
            
            return {
                'cvd': float(cvd_current),
                'cvd_trend': cvd_trend,
                'cvd_strength': float(trend_strength),
                'cvd_sma_20': float(cvd_sma_20),
                'cvd_sma_50': float(cvd_sma_50)
            }
            
        except Exception as e:
            logger.error(f"CVD calculation error: {e}")
            return {'cvd': 0, 'cvd_trend': 'NEUTRAL', 'cvd_strength': 0.5}
    
    def _empty_flow(self) -> Dict:
        return {
            'imbalance_ratio': 0.5,
            'signal': 'BALANCED',
            'confidence': 0.5,
            'weighted_bid_volume': 0,
            'weighted_ask_volume': 0,
            'bid_depth_1pct': 0,
            'ask_depth_1pct': 0,
            'spread_bps': 0,
            'liquidity_score': 0
        }


# ============================================================================
# LIQUIDITY ZONES ANALYZER
# ============================================================================

class LiquidityZonesAnalyzer:
    """Identifies liquidity pools and zones where institutions hunt stops"""
    
    def __init__(self, api_client: PublicAPIClient, symbol: str):
        self.api_client = api_client
        self.symbol = symbol
        self.zones_history = deque(maxlen=50)
    
    def identify_liquidity_zones(self) -> Dict:
        """
        DESCRIPTION: Finds areas with concentrated liquidity (stop losses, limit orders)
        INSTITUTIONAL CONCEPT: Smart money hunts liquidity before reversing
        """
        try:
            klines = self.api_client.get_klines(symbol=self.symbol, interval=Config.TIMEFRAME, limit=100)
            
            if not klines or len(klines) < 20:
                return self._empty_zones()
            
            highs = np.array([float(k[2]) for k in klines])
            lows = np.array([float(k[3]) for k in klines])
            closes = np.array([float(k[4]) for k in klines])
            volumes = np.array([float(k[5]) for k in klines])
            
            current_price = closes[-1]
            
            # Identify swing highs/lows (liquidity resting areas)
            swing_highs = []
            swing_lows = []
            
            for i in range(5, len(highs) - 5):
                if highs[i] == max(highs[i-5:i+5]):
                    swing_highs.append(highs[i])
                if lows[i] == min(lows[i-5:i+5]):
                    swing_lows.append(lows[i])
            
            # Find nearest liquidity zones
            if swing_highs:
                resistance_liquidity = min([h for h in swing_highs if h > current_price], default=current_price * 1.02)
            else:
                resistance_liquidity = current_price * 1.02
            
            if swing_lows:
                support_liquidity = max([l for l in swing_lows if l < current_price], default=current_price * 0.98)
            else:
                support_liquidity = current_price * 0.98
            
            # Calculate liquidity concentration score
            high_volume_bars = volumes[volumes > np.percentile(volumes, 70)]
            liquidity_concentration = len(high_volume_bars) / len(volumes)
            
            # Distance to liquidity
            resistance_distance = ((resistance_liquidity - current_price) / current_price) * 100
            support_distance = ((current_price - support_liquidity) / current_price) * 100
            
            # Determine liquidity bias
            if support_distance < 1.0:
                liquidity_bias = 'NEAR_SUPPORT_LIQUIDITY'
                hunt_probability = 0.75
            elif resistance_distance < 1.0:
                liquidity_bias = 'NEAR_RESISTANCE_LIQUIDITY'
                hunt_probability = 0.75
            else:
                liquidity_bias = 'MID_RANGE'
                hunt_probability = 0.4
            
            result = {
                'resistance_liquidity': float(resistance_liquidity),
                'support_liquidity': float(support_liquidity),
                'resistance_distance_pct': float(resistance_distance),
                'support_distance_pct': float(support_distance),
                'liquidity_concentration': float(liquidity_concentration),
                'liquidity_bias': liquidity_bias,
                'hunt_probability': float(hunt_probability),
                'swing_highs_count': len(swing_highs),
                'swing_lows_count': len(swing_lows)
            }
            
            self.zones_history.append(result)
            return result
            
        except Exception as e:
            logger.error(f"Liquidity zones error: {e}")
            return self._empty_zones()
    
    def detect_fair_value_gaps(self) -> Dict:
        """
        DESCRIPTION: Identifies price imbalances (FVG) - areas where price moved too fast
        INSTITUTIONAL CONCEPT: Markets tend to fill these gaps - high probability zones
        """
        try:
            klines = self.api_client.get_klines(symbol=self.symbol, interval=Config.TIMEFRAME, limit=50)
            
            if not klines or len(klines) < 10:
                return {'fvg_detected': False, 'fvg_type': 'NONE'}
            
            highs = np.array([float(k[2]) for k in klines])
            lows = np.array([float(k[3]) for k in klines])
            
            bullish_fvgs = []
            bearish_fvgs = []
            
            # Detect Fair Value Gaps (3-candle pattern)
            for i in range(2, len(klines)):
                # Bullish FVG: candle[i-2] high < candle[i] low
                if highs[i-2] < lows[i]:
                    gap_size = lows[i] - highs[i-2]
                    bullish_fvgs.append({
                        'top': lows[i],
                        'bottom': highs[i-2],
                        'size': gap_size,
                        'index': i
                    })
                
                # Bearish FVG: candle[i-2] low > candle[i] high
                if lows[i-2] > highs[i]:
                    gap_size = lows[i-2] - highs[i]
                    bearish_fvgs.append({
                        'top': lows[i-2],
                        'bottom': highs[i],
                        'size': gap_size,
                        'index': i
                    })
            
            current_price = float(klines[-1][4])
            
            # Find nearest unfilled gap
            nearest_bullish_fvg = None
            nearest_bearish_fvg = None
            
            for fvg in reversed(bullish_fvgs[-5:]):
                if fvg['bottom'] < current_price < fvg['top']:
                    nearest_bullish_fvg = fvg
                    break
            
            for fvg in reversed(bearish_fvgs[-5:]):
                if fvg['bottom'] < current_price < fvg['top']:
                    nearest_bearish_fvg = fvg
                    break
            
            if nearest_bullish_fvg:
                return {
                    'fvg_detected': True,
                    'fvg_type': 'BULLISH_FVG',
                    'fvg_top': float(nearest_bullish_fvg['top']),
                    'fvg_bottom': float(nearest_bullish_fvg['bottom']),
                    'fvg_size': float(nearest_bullish_fvg['size']),
                    'expected_move': 'FILL_AND_REVERSE_UP'
                }
            elif nearest_bearish_fvg:
                return {
                    'fvg_detected': True,
                    'fvg_type': 'BEARISH_FVG',
                    'fvg_top': float(nearest_bearish_fvg['top']),
                    'fvg_bottom': float(nearest_bearish_fvg['bottom']),
                    'fvg_size': float(nearest_bearish_fvg['size']),
                    'expected_move': 'FILL_AND_REVERSE_DOWN'
                }
            else:
                return {'fvg_detected': False, 'fvg_type': 'NONE'}
                
        except Exception as e:
            logger.error(f"FVG detection error: {e}")
            return {'fvg_detected': False, 'fvg_type': 'NONE'}
    
    def _empty_zones(self) -> Dict:
        return {
            'resistance_liquidity': 0,
            'support_liquidity': 0,
            'resistance_distance_pct': 0,
            'support_distance_pct': 0,
            'liquidity_concentration': 0,
            'liquidity_bias': 'UNKNOWN',
            'hunt_probability': 0,
            'swing_highs_count': 0,
            'swing_lows_count': 0
        }


# ============================================================================
# SMART MONEY CONCEPTS ANALYZER
# ============================================================================

class SmartMoneyAnalyzer:
    """Analyzes institutional behavior using Smart Money Concepts (SMC)"""
    
    def __init__(self, api_client: PublicAPIClient, symbol: str):
        self.api_client = api_client
        self.symbol = symbol
    
    def analyze_market_structure(self) -> Dict:
        """
        DESCRIPTION: Analyzes market structure (Higher Highs, Lower Lows, BOS, CHoCH)
        INSTITUTIONAL CONCEPT: Structure breaks indicate institutional positioning changes
        """
        try:
            klines = self.api_client.get_klines(symbol=self.symbol, interval=Config.TIMEFRAME, limit=100)
            
            if not klines or len(klines) < 20:
                return self._empty_structure()
            
            highs = np.array([float(k[2]) for k in klines])
            lows = np.array([float(k[3]) for k in klines])
            closes = np.array([float(k[4]) for k in klines])
            
            # Identify swing points
            swing_highs_idx = []
            swing_lows_idx = []
            
            for i in range(5, len(highs) - 5):
                if highs[i] == max(highs[i-5:i+5]):
                    swing_highs_idx.append(i)
                if lows[i] == min(lows[i-5:i+5]):
                    swing_lows_idx.append(i)
            
            # Determine market structure
            if len(swing_highs_idx) >= 2 and len(swing_lows_idx) >= 2:
                recent_highs = highs[swing_highs_idx[-2:]]
                recent_lows = lows[swing_lows_idx[-2:]]
                
                # Bullish structure: Higher Highs and Higher Lows
                if recent_highs[-1] > recent_highs[-2] and recent_lows[-1] > recent_lows[-2]:
                    structure = 'BULLISH_STRUCTURE'
                    structure_strength = 0.8
                # Bearish structure: Lower Highs and Lower Lows
                elif recent_highs[-1] < recent_highs[-2] and recent_lows[-1] < recent_lows[-2]:
                    structure = 'BEARISH_STRUCTURE'
                    structure_strength = 0.8
                else:
                    structure = 'RANGING'
                    structure_strength = 0.5
            else:
                structure = 'RANGING'
                structure_strength = 0.5
            
            # Detect Break of Structure (BOS)
            bos_detected = False
            if len(swing_highs_idx) >= 2:
                last_swing_high = highs[swing_highs_idx[-2]]
                if closes[-1] > last_swing_high:
                    bos_detected = True
                    bos_type = 'BULLISH_BOS'
                    
            if len(swing_lows_idx) >= 2:
                last_swing_low = lows[swing_lows_idx[-2]]
                if closes[-1] < last_swing_low:
                    bos_detected = True
                    bos_type = 'BEARISH_BOS'
            
            return {
                'market_structure': structure,
                'structure_strength': float(structure_strength),
                'bos_detected': bos_detected,
                'bos_type': bos_type if bos_detected else 'NONE',
                'swing_highs_count': len(swing_highs_idx),
                'swing_lows_count': len(swing_lows_idx)
            }
            
        except Exception as e:
            logger.error(f"Market structure error: {e}")
            return self._empty_structure()
    
    def detect_order_blocks(self) -> Dict:
        """
        DESCRIPTION: Identifies Order Blocks - where institutions placed large orders
        INSTITUTIONAL CONCEPT: Price tends to respect these zones on retest
        """
        try:
            klines = self.api_client.get_klines(symbol=self.symbol, interval=Config.TIMEFRAME, limit=50)
            
            if not klines or len(klines) < 10:
                return {'order_block_detected': False}
            
            opens = np.array([float(k[1]) for k in klines])
            highs = np.array([float(k[2]) for k in klines])
            lows = np.array([float(k[3]) for k in klines])
            closes = np.array([float(k[4]) for k in klines])
            
            bullish_obs = []
            bearish_obs = []
            
            # Look for strong moves preceded by consolidation
            for i in range(3, len(klines) - 1):
                price_change = abs(closes[i] - opens[i])
                avg_change = np.mean(np.abs(closes[i-3:i] - opens[i-3:i]))
                
                # Bullish Order Block: strong bullish candle
                if closes[i] > opens[i] and price_change > avg_change * 1.5:
                    bullish_obs.append({
                        'top': highs[i-1],
                        'bottom': lows[i-1],
                        'strength': price_change / avg_change
                    })
                
                # Bearish Order Block: strong bearish candle
                if closes[i] < opens[i] and price_change > avg_change * 1.5:
                    bearish_obs.append({
                        'top': highs[i-1],
                        'bottom': lows[i-1],
                        'strength': price_change / avg_change
                    })
            
            current_price = closes[-1]
            
            # Find relevant order blocks near current price
            relevant_bullish = [ob for ob in bullish_obs if abs(ob['bottom'] - current_price) / current_price < 0.02]
            relevant_bearish = [ob for ob in bearish_obs if abs(ob['top'] - current_price) / current_price < 0.02]
            
            if relevant_bullish:
                return {
                    'order_block_detected': True,
                    'ob_type': 'BULLISH_OB',
                    'ob_top': float(relevant_bullish[-1]['top']),
                    'ob_bottom': float(relevant_bullish[-1]['bottom']),
                    'ob_strength': float(relevant_bullish[-1]['strength']),
                    'expected_reaction': 'BOUNCE_UP'
                }
            elif relevant_bearish:
                return {
                    'order_block_detected': True,
                    'ob_type': 'BEARISH_OB',
                    'ob_top': float(relevant_bearish[-1]['top']),
                    'ob_bottom': float(relevant_bearish[-1]['bottom']),
                    'ob_strength': float(relevant_bearish[-1]['strength']),
                    'expected_reaction': 'REJECTION_DOWN'
                }
            else:
                return {'order_block_detected': False}
                
        except Exception as e:
            logger.error(f"Order block detection error: {e}")
            return {'order_block_detected': False}
    
    def _empty_structure(self) -> Dict:
        return {
            'market_structure': 'RANGING',
            'structure_strength': 0.5,
            'bos_detected': False,
            'bos_type': 'NONE',
            'swing_highs_count': 0,
            'swing_lows_count': 0
        }


# ============================================================================
# INSTITUTIONAL SIGNAL GENERATOR
# ============================================================================

class InstitutionalSignalGenerator:
    """Generates high-confidence institutional-grade trading signals"""
    
    def __init__(self, api_client: PublicAPIClient, symbol: str):
        self.api_client = api_client
        self.symbol = symbol
        self.order_flow = OrderFlowAnalyzer(api_client, symbol)
        self.liquidity_zones = LiquidityZonesAnalyzer(api_client, symbol)
        self.smart_money = SmartMoneyAnalyzer(api_client, symbol)
        self.last_signal_time = None
        self.signals_today = 0
        self.daily_reset_time = datetime.now().date()
    
    def generate_signal(self) -> Optional[Dict]:
        """
        Main signal generation with institutional filters
        """
        try:
            # Reset daily signal counter
            if datetime.now().date() > self.daily_reset_time:
                self.signals_today = 0
                self.daily_reset_time = datetime.now().date()
            
            # Check signal cooldown
            if self.last_signal_time:
                time_since_last = (datetime.now() - self.last_signal_time).seconds
                if time_since_last < Config.SIGNAL_COOLDOWN:
                    return None
            
            # Check daily limit
            if self.signals_today >= Config.MAX_SIGNALS_PER_DAY:
                logger.info(f"Daily signal limit reached: {self.signals_today}")
                return None
            
            # Get current price
            current_price = self.api_client.get_current_price(self.symbol)
            
            # Gather all institutional data
            logger.info("Analyzing order flow imbalance...")
            order_flow = self.order_flow.analyze_order_flow_imbalance()
            
            logger.info("Detecting large orders...")
            large_orders = self.order_flow.detect_large_orders()
            
            logger.info("Calculating CVD...")
            cvd = self.order_flow.calculate_cvd()
            
            logger.info("Identifying liquidity zones...")
            liquidity = self.liquidity_zones.identify_liquidity_zones()
            
            logger.info("Detecting fair value gaps...")
            fvg = self.liquidity_zones.detect_fair_value_gaps()
            
            logger.info("Analyzing market structure...")
            structure = self.smart_money.analyze_market_structure()
            
            logger.info("Detecting order blocks...")
            order_blocks = self.smart_money.detect_order_blocks()
            
            # INSTITUTIONAL SCORING SYSTEM
            bullish_score = 0
            bearish_score = 0
            
            # 1. Order Flow Imbalance (30% weight)
            if order_flow['signal'] == 'STRONG_BUY_PRESSURE':
                bullish_score += order_flow['confidence'] * 0.3
            elif order_flow['signal'] == 'STRONG_SELL_PRESSURE':
                bearish_score += order_flow['confidence'] * 0.3
            
            # 2. Whale Activity (20% weight)
            if large_orders['large_orders_detected']:
                if large_orders['whale_activity'] == 'WHALE_ACCUMULATION':
                    bullish_score += 0.2
                elif large_orders['whale_activity'] == 'WHALE_DISTRIBUTION':
                    bearish_score += 0.2
            
            # 3. CVD Trend (20% weight)
            if cvd['cvd_trend'] == 'STRONG_BULLISH':
                bullish_score += cvd['cvd_strength'] * 0.2
            elif cvd['cvd_trend'] == 'STRONG_BEARISH':
                bearish_score += cvd['cvd_strength'] * 0.2
            
            # 4. Market Structure (15% weight)
            if structure['market_structure'] == 'BULLISH_STRUCTURE':
                bullish_score += structure['structure_strength'] * 0.15
            elif structure['market_structure'] == 'BEARISH_STRUCTURE':
                bearish_score += structure['structure_strength'] * 0.15
            
            # 5. Liquidity Hunt (10% weight)
            if liquidity['liquidity_bias'] == 'NEAR_SUPPORT_LIQUIDITY':
                bullish_score += liquidity['hunt_probability'] * 0.1
            elif liquidity['liquidity_bias'] == 'NEAR_RESISTANCE_LIQUIDITY':
                bearish_score += liquidity['hunt_probability'] * 0.1
            
            # 6. Order Blocks (5% weight)
            if order_blocks.get('order_block_detected'):
                if order_blocks['ob_type'] == 'BULLISH_OB':
                    bullish_score += 0.05
                elif order_blocks['ob_type'] == 'BEARISH_OB':
                    bearish_score += 0.05
            
            # Generate signal
            signal = None
            
            if bullish_score > Config.MIN_CONFIDENCE and bullish_score > bearish_score:
                signal = self._create_signal(
                    'BUY',
                    current_price,
                    bullish_score,
                    order_flow,
                    large_orders,
                    cvd,
                    liquidity,
                    fvg,
                    structure,
                    order_blocks
                )
            elif bearish_score > Config.MIN_CONFIDENCE and bearish_score > bullish_score:
                signal = self._create_signal(
                    'SELL',
                    current_price,
                    bearish_score,
                    order_flow,
                    large_orders,
                    cvd,
                    liquidity,
                    fvg,
                    structure,
                    order_blocks
                )
            
            if signal:
                self.last_signal_time = datetime.now()
                self.signals_today += 1
                logger.info(f"Signal generated! Total today: {self.signals_today}")
            
            return signal
            
        except Exception as e:
            logger.error(f"Signal generation error: {e}")
            return None
    
    def _create_signal(self, direction: str, price: float, confidence: float,
                      order_flow: Dict, large_orders: Dict, cvd: Dict,
                      liquidity: Dict, fvg: Dict, structure: Dict, order_blocks: Dict) -> Dict:
        """Create detailed signal with all institutional context"""
        
        # Calculate targets
        if direction == 'BUY':
            stop_loss = price * 0.985  # 1.5% stop
            take_profit = price * 1.025  # 2.5% target
        else:
            stop_loss = price * 1.015
            take_profit = price * 0.975
        
        return {
            'timestamp': datetime.now().isoformat(),
            'direction': direction,
            'entry_price': float(price),
            'stop_loss': float(stop_loss),
            'take_profit': float(take_profit),
            'confidence': float(confidence),
            'risk_reward_ratio': abs(take_profit - price) / abs(price - stop_loss),
            
            # Institutional Context
            'order_flow_imbalance': order_flow,
            'whale_activity': large_orders,
            'cvd_analysis': cvd,
            'liquidity_zones': liquidity,
            'fair_value_gap': fvg,
            'market_structure': structure,
            'order_blocks': order_blocks
        }


# ============================================================================
# TELEGRAM ALERT SYSTEM
# ============================================================================

class TelegramAlerter:
    """Professional alert system with detailed descriptions"""
    
    def __init__(self):
        self.application = Application.builder().token(Config.TELEGRAM_TOKEN).build()
        self.chat_id = Config.TELEGRAM_CHAT_ID
    
    async def send_institutional_alert(self, signal: Dict):
        """
        Send comprehensive institutional-grade alert
        """
        try:
            direction = signal['direction']
            emoji = "🟢" if direction == 'BUY' else "🔴"
            
            message = f"""
{emoji} INSTITUTIONAL SIGNAL: {direction} {emoji}

━━━━━━━━━━━━━━━━━━━━━━━━
📊 TRADE SETUP
━━━━━━━━━━━━━━━━━━━━━━━━
Entry Price: ${signal['entry_price']:,.2f}
Stop Loss: ${signal['stop_loss']:,.2f}
Take Profit: ${signal['take_profit']:,.2f}
Confidence: {signal['confidence']*100:.1f}%
Risk/Reward: 1:{signal['risk_reward_ratio']:.2f}

━━━━━━━━━━━━━━━━━━━━━━━━
💼 INSTITUTIONAL ANALYSIS
━━━━━━━━━━━━━━━━━━━━━━━━

🔷 ORDER FLOW IMBALANCE
{self._format_order_flow(signal['order_flow_imbalance'])}

🐋 WHALE ACTIVITY
{self._format_whale_activity(signal['whale_activity'])}

📈 CUMULATIVE VOLUME DELTA (CVD)
{self._format_cvd(signal['cvd_analysis'])}

💧 LIQUIDITY ZONES
{self._format_liquidity(signal['liquidity_zones'])}

⚡ FAIR VALUE GAP
{self._format_fvg(signal['fair_value_gap'])}

🏗️ MARKET STRUCTURE
{self._format_structure(signal['market_structure'])}

📦 ORDER BLOCKS
{self._format_order_blocks(signal['order_blocks'])}

━━━━━━━━━━━━━━━━━━━━━━━━
⏰ Time: {signal['timestamp']}
━━━━━━━━━━━━━━━━━━━━━━━━
"""
            
            await self.application.bot.send_message(
                chat_id=self.chat_id,
                text=message,
                parse_mode='HTML'
            )
            
            logger.info("Institutional alert sent successfully")
            
        except Exception as e:
            logger.error(f"Error sending alert: {e}")
    
    def _format_order_flow(self, data: Dict) -> str:
        return f"""Signal: {data['signal']}
Imbalance Ratio: {data['imbalance_ratio']:.2%}
Confidence: {data['confidence']:.1%}
Spread: {data['spread_bps']:.2f} bps
Liquidity Score: {data['liquidity_score']:.2f}

📖 What This Means:
Order flow imbalance shows the buying/selling pressure in the order book. A strong imbalance indicates institutions are positioning heavily on one side."""
    
    def _format_whale_activity(self, data: Dict) -> str:
        if not data.get('large_orders_detected'):
            return "No significant whale activity detected"
        
        return f"""Activity: {data['whale_activity']}
Whale Bias: {data['whale_bias']:.2%}
Large Buy Volume: {data['large_buy_volume']:,.2f}
Large Sell Volume: {data['large_sell_volume']:,.2f}

📖 What This Means:
Whale activity represents large institutional orders. When whales accumulate, they're positioning for upward moves. Distribution suggests selling into strength."""
    
    def _format_cvd(self, data: Dict) -> str:
        return f"""Trend: {data['cvd_trend']}
Strength: {data['cvd_strength']:.2%}
Current CVD: {data['cvd']:,.0f}

📖 What This Means:
CVD tracks cumulative buying minus selling pressure. Persistent positive CVD shows institutions are net buyers, indicating accumulation."""
    
    def _format_liquidity(self, data: Dict) -> str:
        return f"""Resistance Liquidity: ${data['resistance_liquidity']:,.2f} ({data['resistance_distance_pct']:.2f}% away)
Support Liquidity: ${data['support_liquidity']:,.2f} ({data['support_distance_pct']:.2f}% away)
Liquidity Bias: {data['liquidity_bias']}
Hunt Probability: {data['hunt_probability']:.2%}
Concentration Score: {data['liquidity_concentration']:.2%}

📖 What This Means:
Liquidity zones are areas where stop losses cluster. Institutions often hunt these levels before reversing, creating high-probability trade setups."""
    
    def _format_fvg(self, data: Dict) -> str:
        if not data.get('fvg_detected'):
            return "No fair value gap detected"
        
        fvg_info = f"Type: {data['fvg_type']}\n"
        fvg_info += f"Top: ${data['fvg_top']:,.2f}\n"
        fvg_info += f"Bottom: ${data['fvg_bottom']:,.2f}\n"
        fvg_info += f"Expected Move: {data['expected_move']}\n\n"
        fvg_info += "📖 What This Means:\n"
        fvg_info += "Fair Value Gaps are price imbalances where the market moved too quickly. Price tends to fill these gaps before continuing, offering reentry opportunities."
        
        return fvg_info
    
    def _format_structure(self, data: Dict) -> str:
        return f"""Structure: {data['market_structure']}
Strength: {data['structure_strength']:.2%}
BOS Detected: {data['bos_detected']}
{f"BOS Type: {data['bos_type']}" if data['bos_detected'] else ''}

📖 What This Means:
Market structure shows if institutions are driving bullish (HH, HL) or bearish (LH, LL) trends. Break of Structure signals trend changes."""
    
    def _format_order_blocks(self, data: Dict) -> str:
        if not data.get('order_block_detected'):
            return "No order blocks detected near price"
        
        return f"""Type: {data['ob_type']}
Top: ${data['ob_top']:,.2f}
Bottom: ${data['ob_bottom']:,.2f}
Strength: {data['ob_strength']:.2f}x
Expected Reaction: {data['expected_reaction']}

📖 What This Means:
Order Blocks mark where institutions placed large orders. Price respects these zones on retest, offering high-probability support/resistance levels."""


# ============================================================================
# MAIN BOT
# ============================================================================

class InstitutionalTradingBot:
    """Main institutional-grade trading bot"""
    
    def __init__(self):
        self.api_client = PublicAPIClient()
        self.signal_generator = InstitutionalSignalGenerator(self.api_client, Config.SYMBOL)
        self.alerter = TelegramAlerter()
    
    async def run(self):
        """Main execution loop"""
        logger.info("=" * 60)
        logger.info("INSTITUTIONAL BITCOIN TRADING BOT")
        logger.info("Focus: Liquidity, Order Flow, Smart Money Concepts")
        logger.info("=" * 60)
        
        # Test API
        if not self._test_api():
            logger.error("API test failed. Exiting.")
            return
        
        # Send startup message
        await self.alerter.application.bot.send_message(
            chat_id=self.alerter.chat_id,
            text="🤖 Institutional Trading Bot ONLINE\n\nMonitoring liquidity, order flow, and smart money..."
        )
        
        while True:
            try:
                logger.info(f"\n{'='*60}")
                logger.info(f"Analysis Cycle: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                logger.info(f"{'='*60}")
                
                # Generate signal
                signal = self.signal_generator.generate_signal()
                
                if signal:
                    logger.info(f"✅ SIGNAL GENERATED: {signal['direction']} @ ${signal['entry_price']:,.2f}")
                    await self.alerter.send_institutional_alert(signal)
                else:
                    logger.info("No signal generated (filters not met or cooldown active)")
                
                # Wait for next analysis
                logger.info(f"\nNext analysis in {Config.ANALYSIS_INTERVAL} seconds...")
                await asyncio.sleep(Config.ANALYSIS_INTERVAL)
                
            except KeyboardInterrupt:
                logger.info("\nBot stopped by user")
                break
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                await asyncio.sleep(60)
    
    def _test_api(self) -> bool:
        """Test API connectivity"""
        try:
            price = self.api_client.get_current_price(Config.SYMBOL)
            if price > 0:
                logger.info(f"✅ API Connected | BTC Price: ${price:,.2f}")
                return True
            return False
        except Exception as e:
            logger.error(f"API test failed: {e}")
            return False


# ============================================================================
# ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    bot = InstitutionalTradingBot()
    asyncio.run(bot.run())
