//+------------------------------------------------------------------+
//|                                         AITradingCompanion.mq5   |
//|         AI Autonomous Trading System — Native MT5 Chart EA       |
//|  Displays real MT5 chart prices, positions, SL/TP, entry markers |
//|  and live AI analysis/signals from the local Python backend.     |
//|  NEVER fabricates data. NEVER bypasses M18 Risk Firewall.        |
//+------------------------------------------------------------------+
#property copyright "AI Autonomous Trading System"
#property version   "1.00"
#property strict

input string InpBackendUrl       = "http://127.0.0.1:8000"; // Local FastAPI Backend URL
input int    InpPollSeconds      = 5;                       // Backend Poll Interval (sec)
input bool   InpShowPositionLines= true;                    // Draw Position Entry/SL/TP Lines
input bool   InpShowEntryMarkers = true;                    // Draw Real BUY/SELL Entry Arrows
input color  InpPanelBg          = C'11,16,27';             // HUD Background Color
input color  InpPanelBorder      = C'30,41,59';             // HUD Border Color

string g_prefix = "AITC_";
string g_backendState = "CONNECTING";
string g_execMode     = "MT5_DEMO";
string g_killSwitch   = "UNKNOWN";
string g_regime       = "UNAVAILABLE";
string g_trend        = "NEUTRAL";
string g_signal       = "NONE";
string g_confidence   = "0.0%";
string g_reason       = "Waiting for backend...";
string g_lastSyncUtc  = "--";

//+------------------------------------------------------------------+
//| Convert ENUM_TIMEFRAMES to backend string                        |
//+------------------------------------------------------------------+
string TimeframeToString(const ENUM_TIMEFRAMES tf)
{
   switch(tf)
   {
      case PERIOD_M1:  return "M1";
      case PERIOD_M2:  return "M2";
      case PERIOD_M3:  return "M3";
      case PERIOD_M4:  return "M4";
      case PERIOD_M5:  return "M5";
      case PERIOD_M6:  return "M6";
      case PERIOD_M10: return "M10";
      case PERIOD_M12: return "M12";
      case PERIOD_M15: return "M15";
      case PERIOD_M20: return "M20";
      case PERIOD_M30: return "M30";
      case PERIOD_H1:  return "H1";
      case PERIOD_H2:  return "H2";
      case PERIOD_H3:  return "H3";
      case PERIOD_H4:  return "H4";
      case PERIOD_H6:  return "H6";
      case PERIOD_H8:  return "H8";
      case PERIOD_H12: return "H12";
      case PERIOD_D1:  return "D1";
      case PERIOD_W1:  return "W1";
      case PERIOD_MN1: return "MN1";
      default:         return "M15";
   }
}

//+------------------------------------------------------------------+
//| Delete all objects created by this companion                     |
//+------------------------------------------------------------------+
void ClearCompanionObjects()
{
   ObjectsDeleteAll(0, g_prefix);
}

//+------------------------------------------------------------------+
//| Helper to create or update a HUD label                           |
//+------------------------------------------------------------------+
void SetLabel(const string name, const int x, const int y, const string text, const color clr, const int fontSize = 9, const bool bold = false)
{
   string objName = g_prefix + name;
   if(ObjectFind(0, objName) < 0)
   {
      ObjectCreate(0, objName, OBJ_LABEL, 0, 0, 0);
      ObjectSetInteger(0, objName, OBJPROP_CORNER, CORNER_LEFT_UPPER);
      ObjectSetInteger(0, objName, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, objName, OBJPROP_HIDDEN, true);
   }
   ObjectSetInteger(0, objName, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, objName, OBJPROP_YDISTANCE, y);
   ObjectSetString(0, objName, OBJPROP_TEXT, text);
   ObjectSetString(0, objName, OBJPROP_FONT, bold ? "Consolas Bold" : "Consolas");
   ObjectSetInteger(0, objName, OBJPROP_FONTSIZE, fontSize);
   ObjectSetInteger(0, objName, OBJPROP_COLOR, clr);
}

//+------------------------------------------------------------------+
//| Fetch real AI & risk context from local Python backend           |
//+------------------------------------------------------------------+
void FetchBackendContext()
{
   string sym = Symbol();
   string tf  = TimeframeToString((ENUM_TIMEFRAMES)Period());
   string url = InpBackendUrl + "/api/v1/mt5/companion-context?symbol=" + sym + "&timeframe=" + tf + "&format=kv";

   char postData[];
   char resultData[];
   string resultHeaders = "";

   ResetLastError();
   int code = WebRequest("GET", url, "", NULL, 1500, postData, 0, resultData, resultHeaders);
   int err  = GetLastError();

   if(code == -1)
   {
      if(err == 4014)
      {
         g_backendState = "ALLOW_WEBREQUEST_URL";
         g_reason       = "Add " + InpBackendUrl + " in Tools->Options->Expert Advisors";
      }
      else
      {
         g_backendState = "OFFLINE (err=" + IntegerToString(err) + ")";
         g_reason       = "Start local backend or check " + InpBackendUrl;
      }
      return;
   }

   if(code != 200)
   {
      g_backendState = "HTTP_" + IntegerToString(code);
      return;
   }

   g_backendState = "CONNECTED";
   string body = CharArrayToString(resultData, 0, WHOLE_ARRAY, CP_UTF8);
   string lines[];
   int n = StringSplit(body, '\n', lines);
   for(int i = 0; i < n; i++)
   {
      string line = lines[i];
      StringTrimRight(line);
      StringTrimLeft(line);
      if(StringLen(line) == 0)
         continue;
      int eq = StringFind(line, "=");
      if(eq <= 0)
         continue;
      string k = StringSubstr(line, 0, eq);
      string v = StringSubstr(line, eq + 1);

      if(k == "execution_mode")      g_execMode   = v;
      else if(k == "kill_switch_active") g_killSwitch = (v == "True" || v == "true") ? "ACTIVE" : "ARMED_OK";
      else if(k == "regime")         g_regime     = v;
      else if(k == "trend")          g_trend      = v;
      else if(k == "signal")         g_signal     = v;
      else if(k == "confidence")     g_confidence = DoubleToString(StringToDouble(v) * 100.0, 1) + "%";
      else if(k == "reason")         g_reason     = v;
      else if(k == "timestamp_utc")  g_lastSyncUtc= StringSubstr(v, 11, 8) + " UTC";
   }
}

//+------------------------------------------------------------------+
//| Draw native HLines & Arrows for real MT5 positions and orders    |
//+------------------------------------------------------------------+
void DrawPositionsAndOrders()
{
   // Remove dynamic trade objects first
   int totalObjs = ObjectsTotal(0);
   for(int i = totalObjs - 1; i >= 0; i--)
   {
      string nm = ObjectName(0, i);
      if(StringFind(nm, g_prefix + "POS_") == 0 || StringFind(nm, g_prefix + "ORD_") == 0)
         ObjectDelete(0, nm);
   }

   string sym = Symbol();

   int totalPos = PositionsTotal();
   for(int i = 0; i < totalPos; i++)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || !PositionSelectByTicket(ticket))
         continue;
      if(PositionGetString(POSITION_SYMBOL) != sym)
         continue;

      long     ptype   = PositionGetInteger(POSITION_TYPE);
      double   entry   = PositionGetDouble(POSITION_PRICE_OPEN);
      double   sl      = PositionGetDouble(POSITION_SL);
      double   tp      = PositionGetDouble(POSITION_TP);
      double   vol     = PositionGetDouble(POSITION_VOLUME);
      datetime ptime   = (datetime)PositionGetInteger(POSITION_TIME);
      bool     isBuy   = (ptype == POSITION_TYPE_BUY);

      if(InpShowPositionLines)
      {
         string eName = g_prefix + "POS_E_" + IntegerToString((long)ticket);
         ObjectCreate(0, eName, OBJ_HLINE, 0, 0, entry);
         ObjectSetInteger(0, eName, OBJPROP_COLOR, isBuy ? clrLimeGreen : clrOrangeRed);
         ObjectSetInteger(0, eName, OBJPROP_STYLE, STYLE_SOLID);
         ObjectSetInteger(0, eName, OBJPROP_WIDTH, 1);
         ObjectSetString(0, eName, OBJPROP_TEXT, StringFormat("#%I64u %s %.2f", ticket, isBuy ? "BUY" : "SELL", vol));

         if(sl > 0.0)
         {
            string slName = g_prefix + "POS_SL_" + IntegerToString((long)ticket);
            ObjectCreate(0, slName, OBJ_HLINE, 0, 0, sl);
            ObjectSetInteger(0, slName, OBJPROP_COLOR, clrRed);
            ObjectSetInteger(0, slName, OBJPROP_STYLE, STYLE_DASH);
            ObjectSetString(0, slName, OBJPROP_TEXT, StringFormat("#%I64u SL", ticket));
         }
         if(tp > 0.0)
         {
            string tpName = g_prefix + "POS_TP_" + IntegerToString((long)ticket);
            ObjectCreate(0, tpName, OBJ_HLINE, 0, 0, tp);
            ObjectSetInteger(0, tpName, OBJPROP_COLOR, clrLime);
            ObjectSetInteger(0, tpName, OBJPROP_STYLE, STYLE_DASH);
            ObjectSetString(0, tpName, OBJPROP_TEXT, StringFormat("#%I64u TP", ticket));
         }
      }

      if(InpShowEntryMarkers)
      {
         string aName = g_prefix + "POS_A_" + IntegerToString((long)ticket);
         ObjectCreate(0, aName, isBuy ? OBJ_ARROW_BUY : OBJ_ARROW_SELL, 0, ptime, entry);
         ObjectSetInteger(0, aName, OBJPROP_COLOR, isBuy ? clrLime : clrRed);
         ObjectSetInteger(0, aName, OBJPROP_WIDTH, 2);
      }
   }

   int totalOrd = OrdersTotal();
   for(int i = 0; i < totalOrd; i++)
   {
      ulong oticket = OrderGetTicket(i);
      if(oticket == 0 || !OrderSelect(oticket))
         continue;
      if(OrderGetString(ORDER_SYMBOL) != sym)
         continue;

      double oprice = OrderGetDouble(ORDER_PRICE_OPEN);
      double ovol   = OrderGetDouble(ORDER_VOLUME_CURRENT);
      if(InpShowPositionLines && oprice > 0.0)
      {
         string oName = g_prefix + "ORD_E_" + IntegerToString((long)oticket);
         ObjectCreate(0, oName, OBJ_HLINE, 0, 0, oprice);
         ObjectSetInteger(0, oName, OBJPROP_COLOR, clrMediumPurple);
         ObjectSetInteger(0, oName, OBJPROP_STYLE, STYLE_DOT);
         ObjectSetString(0, oName, OBJPROP_TEXT, StringFormat("Pending #%I64u %.2f", oticket, ovol));
      }
   }
}

//+------------------------------------------------------------------+
//| Render Native MT5 Chart HUD                                      |
//+------------------------------------------------------------------+
void RenderHUD()
{
   string bgName = g_prefix + "HUD_BG";
   if(ObjectFind(0, bgName) < 0)
   {
      ObjectCreate(0, bgName, OBJ_RECTANGLE_LABEL, 0, 0, 0);
      ObjectSetInteger(0, bgName, OBJPROP_CORNER, CORNER_LEFT_UPPER);
      ObjectSetInteger(0, bgName, OBJPROP_XDISTANCE, 10);
      ObjectSetInteger(0, bgName, OBJPROP_YDISTANCE, 18);
      ObjectSetInteger(0, bgName, OBJPROP_XSIZE, 430);
      ObjectSetInteger(0, bgName, OBJPROP_YSIZE, 168);
      ObjectSetInteger(0, bgName, OBJPROP_BGCOLOR, InpPanelBg);
      ObjectSetInteger(0, bgName, OBJPROP_BORDER_TYPE, BORDER_FLAT);
      ObjectSetInteger(0, bgName, OBJPROP_COLOR, InpPanelBorder);
      ObjectSetInteger(0, bgName, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, bgName, OBJPROP_HIDDEN, true);
   }

   string sym    = Symbol();
   int    digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
   double bid    = SymbolInfoDouble(sym, SYMBOL_BID);
   double ask    = SymbolInfoDouble(sym, SYMBOL_ASK);
   long   spread = SymbolInfoInteger(sym, SYMBOL_SPREAD);

   double o = iOpen(sym, PERIOD_CURRENT, 0);
   double h = iHigh(sym, PERIOD_CURRENT, 0);
   double l = iLow(sym, PERIOD_CURRENT, 0);
   double c = iClose(sym, PERIOD_CURRENT, 0);

   int symPosCount = 0;
   double symNetLots = 0.0;
   double symPnl = 0.0;
   for(int i = 0; i < PositionsTotal(); i++)
   {
      ulong tk = PositionGetTicket(i);
      if(tk == 0 || !PositionSelectByTicket(tk)) continue;
      if(PositionGetString(POSITION_SYMBOL) != sym) continue;
      symPosCount++;
      double v = PositionGetDouble(POSITION_VOLUME);
      symNetLots += (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? v : -v;
      symPnl += PositionGetDouble(POSITION_PROFIT);
   }

   color sigClr = clrSilver;
   if(g_signal == "BUY") sigClr = clrLime;
   else if(g_signal == "SELL") sigClr = clrOrangeRed;

   color beClr = (g_backendState == "CONNECTED") ? clrLime : clrGold;

   SetLabel("L1", 20, 26, StringFormat("AI TRADING COMPANION  |  %s  %s", sym, TimeframeToString((ENUM_TIMEFRAMES)Period())), clrAqua, 9, true);
   SetLabel("L2", 20, 44, StringFormat("Bid: %s   Ask: %s   Spread: %I64d pts", DoubleToString(bid, digits), DoubleToString(ask, digits), spread), clrWhite, 9);
   SetLabel("L3", 20, 60, StringFormat("Bar[0] O:%s H:%s L:%s C:%s", DoubleToString(o, digits), DoubleToString(h, digits), DoubleToString(l, digits), DoubleToString(c, digits)), clrLightGray, 8);
   SetLabel("L4", 20, 78, StringFormat("Backend: %s  |  Mode: %s  |  Kill: %s", g_backendState, g_execMode, g_killSwitch), beClr, 8);
   SetLabel("L5", 20, 96, StringFormat("AI Signal: %s (%s)  |  Regime: %s  |  Trend: %s", g_signal, g_confidence, g_regime, g_trend), sigClr, 9, true);
   SetLabel("L6", 20, 114, StringFormat("Note: %s", StringSubstr(g_reason, 0, 56)), clrSilver, 8);
   SetLabel("L7", 20, 132, StringFormat("%s Pos: %d (Net %.2f lots)  PnL: %.2f %s", sym, symPosCount, symNetLots, symPnl, AccountInfoString(ACCOUNT_CURRENCY)), symPnl >= 0 ? clrLime : clrOrangeRed, 9);
   SetLabel("L8", 20, 150, StringFormat("Acct Bal: %.2f  Eq: %.2f  Sync: %s", AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY), g_lastSyncUtc), clrDarkGray, 8);

   ChartRedraw(0);
}

//+------------------------------------------------------------------+
//| Initialization (runs on attach, symbol change, or TF change)     |
//+------------------------------------------------------------------+
int OnInit()
{
   ClearCompanionObjects();
   FetchBackendContext();
   DrawPositionsAndOrders();
   RenderHUD();
   EventSetTimer(MathMax(1, InpPollSeconds));
   return(INIT_SUCCEEDED);
}

//+------------------------------------------------------------------+
//| Deinitialization                                                 |
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
{
   EventKillTimer();
   ClearCompanionObjects();
   ChartRedraw(0);
}

//+------------------------------------------------------------------+
//| Tick handler                                                     |
//+------------------------------------------------------------------+
void OnTick()
{
   DrawPositionsAndOrders();
   RenderHUD();
}

//+------------------------------------------------------------------+
//| Timer handler                                                    |
//+------------------------------------------------------------------+
void OnTimer()
{
   FetchBackendContext();
   DrawPositionsAndOrders();
   RenderHUD();
}
//+------------------------------------------------------------------+
