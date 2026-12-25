//+------------------------------------------------------------------+
//|                                              ExecutionHelper.mq5 |
//|           AI Autonomous Trading System — M19 Companion EA        |
//|  Local tick-level Break-Even & Trailing Stop helper ONLY.        |
//|  NEVER opens positions, NEVER bypasses Python M18 Risk Engine.   |
//+------------------------------------------------------------------+
#property copyright "AI Autonomous Trading System"
#property version   "1.00"
#property strict

#include <Trade\Trade.mqh>

input bool   InpEnableBreakEven      = true;
input double InpBreakEvenTriggerPips = 15.0;
input double InpBreakEvenOffsetPips  = 2.0;
input bool   InpEnableTrailing       = true;
input double InpTrailingDistPips     = 20.0;
input double InpTrailingStepPips     = 5.0;
input string InpCommentPrefix        = "M19_";

CTrade trade;

int OnInit()
{
   PrintFormat("ExecutionHelper initialized: BE=%s (%.1f/%.1f pips), Trail=%s (%.1f/%.1f pips), Prefix=%s",
               InpEnableBreakEven ? "ON" : "OFF", InpBreakEvenTriggerPips, InpBreakEvenOffsetPips,
               InpEnableTrailing ? "ON" : "OFF", InpTrailingDistPips, InpTrailingStepPips,
               InpCommentPrefix);
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED))
      Print("WARNING: Terminal AutoTrading is currently disabled.");
   return(INIT_SUCCEEDED);
}

void OnDeinit(const int reason)
{
   PrintFormat("ExecutionHelper deinitialized (reason=%d).", reason);
}

double PipSize(const string sym)
{
   int digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   double pt  = SymbolInfoDouble(sym, SYMBOL_POINT);
   return (digits == 3 || digits == 5) ? pt * 10.0 : pt;
}

void OnTick()
{
   int total = PositionsTotal();
   for(int i = 0; i < total; i++)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || !PositionSelectByTicket(ticket))
         continue;

      string comment = PositionGetString(POSITION_COMMENT);
      if(StringFind(comment, InpCommentPrefix) != 0)
         continue;

      string sym     = PositionGetString(POSITION_SYMBOL);
      long   ptype   = PositionGetInteger(POSITION_TYPE);
      double openPx  = PositionGetDouble(POSITION_PRICE_OPEN);
      double curSL   = PositionGetDouble(POSITION_SL);
      double curTP   = PositionGetDouble(POSITION_TP);
      double pip     = PipSize(sym);
      int    digits  = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);

      double bid = SymbolInfoDouble(sym, SYMBOL_BID);
      double ask = SymbolInfoDouble(sym, SYMBOL_ASK);

      // Only move SL monotonically in the profit direction (never widen risk)
      if(ptype == POSITION_TYPE_BUY)
      {
         if(InpEnableBreakEven && (bid - openPx) >= InpBreakEvenTriggerPips * pip)
         {
            double beSL = NormalizeDouble(openPx + InpBreakEvenOffsetPips * pip, digits);
            if(curSL == 0.0 || beSL > curSL)
            {
               if(!trade.PositionModify(ticket, beSL, curTP))
                  PrintFormat("ExecutionHelper BE BUY modify failed ticket=%I64u retcode=%u (%s)",
                              ticket, trade.ResultRetcode(), trade.ResultRetcodeDescription());
            }
         }
         if(InpEnableTrailing)
         {
            double trSL = NormalizeDouble(bid - InpTrailingDistPips * pip, digits);
            if(trSL > openPx && (curSL == 0.0 || (trSL - curSL) >= InpTrailingStepPips * pip))
            {
               if(!trade.PositionModify(ticket, trSL, curTP))
                  PrintFormat("ExecutionHelper Trail BUY modify failed ticket=%I64u retcode=%u (%s)",
                              ticket, trade.ResultRetcode(), trade.ResultRetcodeDescription());
            }
         }
      }
      else if(ptype == POSITION_TYPE_SELL)
      {
         if(InpEnableBreakEven && (openPx - ask) >= InpBreakEvenTriggerPips * pip)
         {
            double beSL = NormalizeDouble(openPx - InpBreakEvenOffsetPips * pip, digits);
            if(curSL == 0.0 || beSL < curSL)
            {
               if(!trade.PositionModify(ticket, beSL, curTP))
                  PrintFormat("ExecutionHelper BE SELL modify failed ticket=%I64u retcode=%u (%s)",
                              ticket, trade.ResultRetcode(), trade.ResultRetcodeDescription());
            }
         }
         if(InpEnableTrailing)
         {
            double trSL = NormalizeDouble(ask + InpTrailingDistPips * pip, digits);
            if(trSL < openPx && (curSL == 0.0 || (curSL - trSL) >= InpTrailingStepPips * pip))
            {
               if(!trade.PositionModify(ticket, trSL, curTP))
                  PrintFormat("ExecutionHelper Trail SELL modify failed ticket=%I64u retcode=%u (%s)",
                              ticket, trade.ResultRetcode(), trade.ResultRetcodeDescription());
            }
         }
      }
   }
}
//+------------------------------------------------------------------+
