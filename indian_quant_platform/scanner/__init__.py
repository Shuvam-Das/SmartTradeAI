"""Scanner package."""
from indian_quant_platform.scanner.regime import MarketRegimeDetector
from indian_quant_platform.scanner.stock_scanner import StockScanner, ScanResult

__all__ = [
    "MarketRegimeDetector",
    "StockScanner",
    "ScanResult",
]
