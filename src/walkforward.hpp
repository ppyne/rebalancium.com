#pragma once

// A fold's validation returns are disjoint from all other validation folds.
// The next training window may include past validation data, never future data.
struct Fold {
    std::size_t begin,split,end;
    Candidate winner;
};

bool same_file(const std::string& a,const std::string& b) {
    if(a.empty() || b.empty()) return false;
    return std::filesystem::weakly_canonical(a)==std::filesystem::weakly_canonical(b) ||
        (std::filesystem::exists(a) && std::filesystem::exists(b) &&
         std::filesystem::equivalent(a,b));
}
template<class Writer>
void write_report(const std::string& path,Writer writer) {
    if(path.empty()) return;
    std::ofstream out(path);
    if(!out) throw std::runtime_error("Cannot write "+path);
    writer(out);
    out.flush();
    if(!out) throw std::runtime_error("Output write failed: "+path);
}

#include "continuous.hpp"

int walkforward(int argc,char** argv) {
    if(argc==3 && std::string(argv[2])=="--help") { usage(); return 0; }
    if(argc<3) throw std::runtime_error("Usage: rebalancium walkforward CSV [options]");
    auto g=parse_grid(argc,argv,true);
    std::vector<std::string> paths{g.account.path,g.account.output,g.summary,g.continuous,g.equity,g.journal};
    for(std::size_t i=0;i<paths.size();++i)
        for(std::size_t j=i+1;j<paths.size();++j)
            if(same_file(paths[i],paths[j]))
                throw std::runtime_error("Input and report files must be distinct");
    auto q=read_csv(g.account.path);
    auto intervals=q.size()-1;
    if(g.train_window>=intervals || g.test_window>intervals-g.train_window)
        throw std::runtime_error("Not enough intervals for a complete training/validation fold");
    const auto count=(intervals-g.train_window)/g.test_window;
    const auto remainder=(intervals-g.train_window)%g.test_window;
    std::cerr<<"Walk-forward: "<<count<<" complete folds | "
             <<g.train_window<<" training intervals | "<<g.test_window
             <<" validation intervals | "<<remainder<<" trailing intervals excluded\n";
    std::vector<Fold> folds;
    folds.reserve(count);
    for(std::size_t i=0;i<count;++i) {
        auto begin=i*g.test_window,split=begin+g.train_window,end=split+g.test_window;
        std::cerr<<"Fold "<<i+1<<"/"<<count<<" | ";
        auto selected=select_candidates(q,g,begin,split,end);
        folds.push_back({begin,split,end,std::move(selected.front())});
    }
    auto output=[&](std::ostream& out) {
        out<<"fold,train_start,train_end,validation_start,validation_end,weight_pct,band_pp,step,"
           <<metrics_header<<'\n'<<std::fixed<<std::setprecision(6);
        for(std::size_t i=0;i<folds.size();++i) {
            const auto& f=folds[i];
            out<<i+1<<','<<q[f.begin].date<<','<<q[f.split].date<<','
               <<q[f.split].date<<','<<q[f.end].date<<',';
            print_candidate(out,f.winner,g.account.capital);
            out<<'\n';
        }
    };
    double sum=0,returns=0,drawdown=0,fees=0,min_weight=100,max_weight=0,
           min_band=100,max_band=0;
    std::size_t wins=0,ties=0,trades=0,changes=0,min_step=folds.front().winner.step,max_step=0;
    std::vector<double> excess;
    for(std::size_t i=0;i<folds.size();++i) {
        const auto& r=folds[i].winner;
        double e=100*(r.validation.final-r.validation_hold)/g.account.capital;
        excess.push_back(e);
        sum+=e;
        returns+=100*(r.validation.final/g.account.capital-1);
        drawdown=std::max(drawdown,100*r.validation.drawdown);
        fees+=r.validation.fees;
        trades+=r.validation.trades;
        if(e>1e-9) ++wins;
        else if(e>=-1e-9) ++ties;
        min_weight=std::min(min_weight,r.weight); max_weight=std::max(max_weight,r.weight);
        min_band=std::min(min_band,r.band); max_band=std::max(max_band,r.band);
        min_step=std::min(min_step,r.step); max_step=std::max(max_step,r.step);
        if(i>0) {
            const auto& p=folds[i-1].winner;
            if(r.weight!=p.weight || r.band!=p.band || r.step!=p.step) ++changes;
        }
    }
    std::sort(excess.begin(),excess.end());
    double median=(excess[(count-1)/2]+excess[count/2])/2;
    auto summary=[&](std::ostream& out) {
        out<<std::fixed<<std::setprecision(6)
           <<"folds,excluded_intervals,positive_excess_folds,zero_excess_folds,negative_excess_folds,win_rate_pct,"
             "mean_excess_pp,median_excess_pp,worst_excess_pp,best_excess_pp,mean_return_pct,"
             "worst_fold_drawdown_pct,total_fold_trades,total_fold_fees_usd,"
             "parameter_changes,min_weight_pct,max_weight_pct,min_band_pp,max_band_pp,min_step,max_step\n"
           <<count<<','<<remainder<<','<<wins<<','<<ties<<','<<count-wins-ties<<','
           <<100.*wins/count<<','<<sum/count<<','<<median<<','<<excess.front()<<','<<excess.back()<<','
           <<returns/count<<','<<drawdown<<','<<trades<<','<<fees<<','<<changes<<','
           <<min_weight<<','<<max_weight<<','<<min_band<<','<<max_band<<','<<min_step<<','<<max_step<<'\n';
    };
    output(std::cout);
    write_report(g.account.output,output);
    write_report(g.summary,summary);
    std::cerr<<std::fixed<<std::setprecision(6)
             <<"Validation summary: "<<wins<<"/"<<count<<" positive excess ("<<100.*wins/count
             <<"%), "<<ties<<" ties | mean excess "<<sum/count<<" pp | median "<<median
             <<" pp | worst fold drawdown "<<drawdown<<"%\n"
             <<"Fold summary describes independent test portfolios.\n";
    if(!g.continuous.empty() || !g.equity.empty() || !g.journal.empty())
        continuous_analysis(q,g,folds);
    return 0;
}
