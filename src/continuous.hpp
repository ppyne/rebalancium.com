#pragma once

// A portfolio stores the marked-to-market value of the risky holding and
// cash. Price-ratio updates preserve risky units between transactions.
constexpr double seconds_per_year=365.25*86400.;
struct Ledger {
    std::string name;
    double risky=0,cash=0,peak=0,previous=0,drawdown=0,fees=0,turnover=0;
    double mean=0,m2=0;
    std::size_t trades=0,switches=0,n=0;
    Ledger(std::string label,double capital,double w)
        :name(std::move(label)),risky(capital*w),cash(capital*(1-w)),peak(capital),previous(capital) {}
    double nav() const { return risky+cash; }
    void mark(double ratio,double accrual) {
        risky*=ratio; cash*=accrual;
        if(!std::isfinite(nav()) || nav()<=0) throw std::runtime_error("Invalid continuous NAV");
    }
    void sample() {
        double value=nav(), ret=value/previous-1;
        ++n;
        double delta=ret-mean;
        mean+=delta/n; m2+=delta*(ret-mean);
        peak=std::max(peak,value);
        drawdown=std::max(drawdown,1-value/peak);
        previous=value;
    }
};

std::ofstream report_stream(const std::string& path) {
    std::ofstream out;
    if(!path.empty()) {
        out.open(path);
        if(!out) throw std::runtime_error("Cannot write "+path);
        out<<std::fixed<<std::setprecision(10);
    }
    return out;
}

void continuous_analysis(const std::vector<Quote>& q,const GridConfig& g,
                         const std::vector<Fold>& folds) {
    const auto& c=g.account;
    const auto start=folds.front().split,last=folds.back().end;
    const double initial_weight=folds.front().winner.weight/100;
    Ledger active("walkforward",c.capital,initial_weight);
    Ledger allocation("allocation_only",c.capital,initial_weight);
    Ledger passive("buy_hold",c.capital,initial_weight);
    Ledger cash("cash",c.capital,0);
    Ledger risky("risky_asset",c.capital,1);
    std::vector<Ledger*> accounts{&active,&allocation,&passive,&cash,&risky};
    auto equity=report_stream(g.equity);
    auto journal=report_stream(g.journal);
    if(equity.is_open()) {
        equity<<"timestamp,fold,price,target_weight_pct,band_pp,step,active_risky_units,active_cash";
        for(auto* a:accounts) equity<<','<<a->name<<"_nav";
        equity<<'\n';
    }
    if(journal.is_open())
        journal<<"timestamp,fold,strategy,reason,side,price,notional,fee,risky_units_after,cash_after,nav_before,nav_after,weight_before_pct,weight_after_pct,target_weight_pct\n";
    auto execute=[&](Ledger& a,std::size_t i,std::size_t fold,double w,bool switching) {
        double before=a.nav(),old_weight=a.risky/before;
        auto trade=rebalance_trade(a.risky,a.cash,w,c);
        if(trade.amount<=0) return;
        ++a.trades; a.fees+=trade.fee; a.turnover+=trade.amount;
        if(switching) ++a.switches;
        if(journal.is_open())
            journal<<q[i].date<<','<<fold+1<<','<<a.name<<','<<(switching?"allocation_change":"rebalance")
                   <<','<<(trade.sell?"sell":"buy")<<','<<q[i].price<<','<<trade.amount<<','<<trade.fee
                   <<','<<a.risky/q[i].price<<','<<a.cash<<','<<before<<','<<a.nav()
                   <<','<<100*old_weight<<','<<100*a.risky/a.nav()<<','<<100*w<<'\n';
    };
    auto record=[&](std::size_t i,std::size_t f) {
        if(!equity.is_open()) return;
        const auto& r=folds[f].winner;
        equity<<q[i].date<<','<<f+1<<','<<q[i].price<<','<<r.weight<<','<<r.band<<','<<r.step
              <<','<<active.risky/q[i].price<<','<<active.cash;
        for(auto* a:accounts) equity<<','<<a->nav();
        equity<<'\n';
    };
    record(start,0);
    bool regular=true;
    const auto interval=q[start+1].seconds-q[start].seconds;
    std::size_t fold=0;
    for(std::size_t i=start+1;i<=last;++i) {
        auto dt=q[i].seconds-q[i-1].seconds;
        if(dt!=interval) regular=false;
        double ratio=q[i].price/q[i-1].price;
        double accrual=c.apy==0?1:std::pow(1+c.apy,dt/seconds_per_year);
        for(auto* a:accounts) a->mark(ratio,accrual);
        if(fold+1<folds.size() && i==folds[fold].end) {
            // At a shared boundary the old schedule is superseded. The new
            // allocation is attempted once only if the target weight changes.
            auto previous=folds[fold].winner.weight;
            ++fold;
            double target=folds[fold].winner.weight;
            if(target!=previous) {
                execute(active,i,fold,target/100,true);
                execute(allocation,i,fold,target/100,true);
            }
        } else {
            const auto& r=folds[fold].winner;
            double w=r.weight/100;
            if((i-folds[fold].split)%r.step==0 &&
               (r.band==0 || std::abs(active.risky/active.nav()-w)+1e-12>=r.band/100))
                execute(active,i,fold,w,false);
        }
        for(auto* a:accounts) a->sample();
        record(i,fold);
    }
    if(equity.is_open()) {equity.flush(); if(!equity) throw std::runtime_error("Equity write failed");}
    if(journal.is_open()) {journal.flush(); if(!journal) throw std::runtime_error("Journal write failed");}
    double years=(q[last].seconds-q[start].seconds)/seconds_per_year;
    auto summary=[&](std::ostream& out) {
        out<<"strategy,start,end,initial_usd,final_usd,return_pct,cagr_pct,max_drawdown_pct,sharpe_rf0,"
             "trades,allocation_changes,turnover_usd,fees_usd,final_risky_units,final_cash\n"
           <<std::fixed<<std::setprecision(10);
        for(auto* a:accounts) {
            double cagr=std::expm1(std::log(a->nav()/c.capital)/years)*100;
            out<<a->name<<','<<q[start].date<<','<<q[last].date<<','<<c.capital<<','<<a->nav()
               <<','<<100*(a->nav()/c.capital-1)<<',';
            if(std::isfinite(cagr)) out<<cagr;
            out<<','<<100*a->drawdown<<',';
            // Sample standard deviation, arithmetic per-interval returns,
            // zero risk-free rate; no Sharpe for irregular data or zero variance.
            if(regular && a->n>1 && a->m2/(a->n-1)>1e-28)
                out<<a->mean/std::sqrt(a->m2/(a->n-1))*std::sqrt(seconds_per_year/interval);
            out<<','<<a->trades<<','<<a->switches<<','<<a->turnover<<','<<a->fees
               <<','<<a->risky/q[last].price<<','<<a->cash<<'\n';
        }
    };
    write_report(g.continuous,summary);
    std::cerr<<std::fixed<<std::setprecision(6)
             <<"Continuous portfolio: "<<active.nav()<<" | allocation-only: "<<allocation.nav()
             <<" | buy-and-hold: "<<passive.nav()<<" | fees: "<<active.fees<<"\n";
}
