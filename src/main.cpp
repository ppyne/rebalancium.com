#include <algorithm>
#include <atomic>
#include <exception>
#include <mutex>
#include <thread>
#include <filesystem>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

struct Quote { std::string date; std::int64_t seconds; double price; };
struct Config {
    double capital = 1000, weight = .5, fee = .001, fixed = .1, apy = 0;
    std::size_t step = 1;
    double min_trade = 0, max_cost = std::numeric_limits<double>::infinity();
    std::vector<double> thresholds{.01,.02,.03,.05,.075};
    std::string path, output;
};
struct Result {
    std::string name;
    double final = 0, drawdown = 0, fees = 0, turnover = 0;
    std::size_t trades = 0;
};
double number(const std::string& s) {
    std::size_t pos = 0;
    double v = std::stod(s, &pos);
    if(pos != s.size() || !std::isfinite(v)) throw std::runtime_error("Invalid number: "+s);
    return v;
}
bool leap(int y) { return y%4==0 && (y%100!=0 || y%400==0); }
std::int64_t timestamp(const std::string& s) {
    static const std::regex re(R"(^([0-9]{4})-([0-9]{2})-([0-9]{2})(T([0-9]{2}):([0-9]{2}):([0-9]{2})Z)?$)");
    std::smatch m;
    if(!std::regex_match(s,m,re)) throw std::runtime_error("Expected UTC ISO date: "+s);
    int y=std::stoi(m[1]), mo=std::stoi(m[2]), d=std::stoi(m[3]);
    int h=m[4].matched?std::stoi(m[5]):0, mi=m[4].matched?std::stoi(m[6]):0,
        se=m[4].matched?std::stoi(m[7]):0;
    int md[]={31,28+int(leap(y)),31,30,31,30,31,31,30,31,30,31};
    if(y<1970 || mo<1 || mo>12 || d<1 || d>md[mo-1] || h>23 || mi>59 || se>59)
        throw std::runtime_error("Invalid calendar date: "+s);
    std::int64_t days=0;
    for(int i=1970;i<y;++i) days+=365+leap(i);
    for(int i=1;i<mo;++i) days+=md[i-1];
    return (days+d-1)*86400+h*3600+mi*60+se;
}
std::vector<Quote> read_csv(const std::string& path) {
    std::ifstream in(path);
    if(!in) throw std::runtime_error("Cannot open "+path);
    std::vector<Quote> data;
    std::string line;
    std::size_t lineno=0;
    while(std::getline(in,line)) {
        ++lineno;
        if(!line.empty() && line.back()=='\r') line.pop_back();
        if(line.empty() || line[0]=='#') continue;
        if(line=="timestamp,price" && data.empty()) continue;
        try {
            auto k=line.find(',');
            if(k==std::string::npos || line.find(',',k+1)!=std::string::npos)
                throw std::runtime_error("Expected timestamp,price");
            Quote q{line.substr(0,k),0,number(line.substr(k+1))};
            q.seconds=timestamp(q.date);
            if(q.price<=0 || (!data.empty() && q.seconds<=data.back().seconds))
                throw std::runtime_error("Price must be positive, dates strictly increasing");
            data.push_back(q);
        } catch(const std::exception& e) { throw std::runtime_error("CSV line "+std::to_string(lineno)+": "+e.what()); }
    }
    if(data.size()<2) throw std::runtime_error("Need at least two prices");
    return data;
}
std::string threshold_name(double t) {
    std::ostringstream s; s<<"band_"<<std::setprecision(8)<<100*t<<"pp"; return s.str();
}
struct Trade {
    double amount=0,fee=0;
    bool sell=false;
};
Trade rebalance_trade(double& risky,double& cash,double w,const Config& c) {
    double value=risky+cash, deviation=risky-w*value;
    if(std::abs(deviation)<=1e-12*value || value<=c.fixed) return {};
    bool sell=deviation>0;
    // Target risky asset = w * final NAV, after paying fees from cash.
    double amount=sell ? (deviation+w*c.fixed)/(1-w*c.fee)
                       : (-deviation-w*c.fixed)/(1+w*c.fee);
    if(amount<=0 || amount<c.min_trade) return {};
    double fee=amount*c.fee+c.fixed;
    double new_risky=risky+(sell?-amount:amount);
    double new_cash=cash+(sell?amount:-amount)-fee;
    if(new_cash<0 && new_cash>=-1e-14*value) new_cash=0;
    if(new_risky<0 && new_risky>=-1e-14*value) new_risky=0;
    // Never borrow, and skip trades that cannot improve the target deviation.
    if(new_risky<0 || new_cash<0 || fee>=value || fee/amount>c.max_cost ||
       std::abs(new_risky/(new_risky+new_cash)-w)>=std::abs(deviation/value)) return {};
    risky=new_risky; cash=new_cash;
    return {amount,fee,sell};
}
Result simulate(const std::vector<Quote>& q, const Config& c,
                std::string name, double w, bool periodic, double band,
                std::size_t begin=0, std::size_t end=0) {
    if(end==0) end=q.size();
    Result r; r.name=std::move(name);
    double risky=c.capital*w, cash=c.capital*(1-w), peak=c.capital;
    const double year=365.25*86400.;
    for(std::size_t i=begin+1;i<end;++i) {
        risky *= q[i].price/q[i-1].price;
        if(c.apy!=0) cash *= std::pow(1+c.apy,(q[i].seconds-q[i-1].seconds)/year);
        double value=risky+cash;
        if(!std::isfinite(value) || value<=0) throw std::runtime_error("Portfolio overflow or underflow");
        if(w>0 && w<1 && (i-begin)%c.step==0 &&
           (periodic || std::abs(risky/value-w)+1e-12>=band)) {
            auto trade=rebalance_trade(risky,cash,w,c);
            if(trade.amount>0) {
                ++r.trades; r.turnover+=trade.amount; r.fees+=trade.fee;
            }
        }
        value=risky+cash;
        peak=std::max(peak,value);
        r.drawdown=std::max(r.drawdown,1-value/peak);
    }
    r.final=risky+cash;
    return r;
}
void usage() {
    std::cout<<"Rebalancium 0.13.0\nUsage: rebalancium CSV [options]\n       rebalancium optimize CSV [options]\n       rebalancium walkforward CSV [options]\n       rebalancium regime CSV [options]\n       rebalancium portfolio --asset NAME=CSV [options]\n"
      "  --capital N          Initial portfolio USD (default 1000)\n"
      "  --weight P           Risky asset target percent (50)\n"
      "  --fee-bps N          Variable cost, basis points of notional (10)\n"
      "  --fixed-fee N        Fixed USD cost per trade (0.10)\n"
      "  --cash-apy P         Constant effective annual cash yield % (0)\n"
      "  --step N             Check every N CSV intervals (1)\n"
      "  --thresholds P,...   Bands in percentage points (1,2,3,5,7.5)\n"
      "  --min-trade N        Minimum trade notional in USD (0)\n"
      "  --max-cost-bps N     Maximum relative trading cost in bps (unlimited)\n"
      "  --output FILE        Write results CSV\n"
      "Optimizer options (rebalancium optimize --help):\n"
      "  --weights LIST       Target weights in percent, list or start:end:step\n"
      "  --bands LIST         Bands in percentage points; 0 means periodic\n"
      "  --steps LIST         Check intervals, integers\n"
      "  --train-pct P        First P% of intervals for training (70)\n"
      "  --threads N          Worker threads (default: available cores, max 4)\n"
      "  --top N              Number of training-ranked candidates to validate (20)\n"
      "  --rank METRIC        excess, return, drawdown, or trades (excess)\n"
      "Walk-forward options (same grid and cost options):\n"
      "  --train-window N     Number of training return intervals (required)\n"
      "  --test-window N      Number of validation return intervals (required)\n"
      "  --summary FILE       Write aggregate validation metrics CSV\n"
      "  --continuous FILE    Write continuous portfolio metrics CSV\n"
      "  --equity FILE        Write continuous equity curve CSV\n"
      "  --trades FILE        Write continuous transaction journal CSV\n"
      "Regime options (same cost options; defaults assume hourly crypto quotes):\n"
      "  --lookback N         SMA/EMA lookback in quotes (4800)\n"
      "  --momentum N         Momentum lookback in intervals (2160)\n"
      "  --vol-window N       Volatility lookback in intervals (720)\n"
      "  --step N             Check every N intervals (24)\n"
      "  --weight P           Common initial risky weight (55)\n"
      "  --risk-on P          Bullish target weight (80)\n"
      "  --risk-off P         Defensive target weight (20)\n"
      "  --target-vol P       Annualized volatility cap input (30)\n"
      "  --band P             Fixed band and volatility target change minimum pp (5)\n"
      "  --start DATE         Evaluation start, exact CSV timestamp\n"
      "  --end DATE           Evaluation end, exact CSV timestamp\n"
      "  --equity FILE        Equity and indicators CSV\n"
      "  --trades FILE        Transaction journal CSV\n";
}
Config parse(int argc,char** argv) {
    Config c; c.path=argv[1];
    for(int i=2;i<argc;++i) {
        std::string key=argv[i];
        if(++i>=argc) throw std::runtime_error("Missing value for "+key);
        std::string v=argv[i];
        if(key=="--capital") c.capital=number(v);
        else if(key=="--weight") c.weight=number(v)/100;
        else if(key=="--fee-bps") c.fee=number(v)/10000;
        else if(key=="--fixed-fee") c.fixed=number(v);
        else if(key=="--cash-apy") c.apy=number(v)/100;
        else if(key=="--min-trade") c.min_trade=number(v);
        else if(key=="--max-cost-bps") c.max_cost=number(v)/10000;
        else if(key=="--step") {
            double n=number(v);
            if(n<1 || n>1e9 || std::floor(n)!=n) throw std::runtime_error("Invalid step");
            c.step=static_cast<std::size_t>(n);
        } else if(key=="--thresholds") {
            c.thresholds.clear(); std::istringstream ss(v); std::string item;
            while(std::getline(ss,item,',')) c.thresholds.push_back(number(item)/100);
            if(c.thresholds.empty() || v.back()==',') throw std::runtime_error("Empty threshold");
        } else if(key=="--output") c.output=v;
        else throw std::runtime_error("Unknown option: "+key);
    }
    if(c.capital<=0 || c.weight<=0 || c.weight>=1 || c.fee<0 || c.fee>=1 ||
       c.fixed<0 || c.apy<=-1 || c.min_trade<0 || c.max_cost<0) throw std::runtime_error("Parameter out of range");
    for(double t:c.thresholds) if(t<=0 || t>=1) throw std::runtime_error("Threshold must be between 0 and 100 pp");
    return c;
}
// The optimizer shares the accounting engine with the ordinary simulator.
#include "optimizer.hpp"
#include "walkforward.hpp"
#include "regime.hpp"
#include "portfolio.hpp"

int main(int argc,char** argv) {
    try {
        if(argc==1 || std::string(argv[1])=="--help") { usage(); return argc==1?1:0; }
        if(std::string(argv[1])=="optimize") return optimize(argc,argv);
        if(std::string(argv[1])=="walkforward") return walkforward(argc,argv);
        if(std::string(argv[1])=="regime") return regime(argc,argv);
        if(std::string(argv[1])=="portfolio") return portfolio(argc,argv);
        Config c=parse(argc,argv);
        auto q=read_csv(c.path);
        std::vector<Result> r;
        r.push_back(simulate(q,c,"cash",0,false,2));
        r.push_back(simulate(q,c,"risky_asset",1,false,2));
        r.push_back(simulate(q,c,"buy_hold",c.weight,false,2));
        r.push_back(simulate(q,c,"periodic",c.weight,true,0));
        for(auto t:c.thresholds) r.push_back(simulate(q,c,threshold_name(t),c.weight,false,t));
        auto print=[&](std::ostream& o){
            o<<"strategy,final_usd,return_pct,max_drawdown_pct,trades,turnover_usd,fees_usd\n";
            o<<std::fixed<<std::setprecision(6);
            for(auto& x:r) o<<x.name<<','<<x.final<<','<<100*(x.final/c.capital-1)<<','
                <<100*x.drawdown<<','<<x.trades<<','<<x.turnover<<','<<x.fees<<'\n';
        };
        std::cerr<<"Period: "<<q.front().date<<" to "<<q.back().date
                 <<" | "<<q.size()<<" quotes | check every "<<c.step<<" interval(s)\n";
        print(std::cout);
        if(!c.output.empty()) {
            std::ofstream out(c.output);
            if(!out) throw std::runtime_error("Cannot write output");
            print(out); out.flush();
            if(!out) throw std::runtime_error("Output write failed");
        }
        return 0;
    } catch(const std::exception& e) {std::cerr<<"Error: "<<e.what()<<'\n'; return 2;}
}
