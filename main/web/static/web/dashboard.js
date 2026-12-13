(function($){
    //var csrfmiddlewaretoken = document.getElementsByName('csrfmiddlewaretoken')[0].value;
    
    // Gateway state check
    var gw_state = function() {
		$.ajax({
			type: "GET",
			url: window.location.pathname + 'manage/',
			data: {s: 'gw_state'},
			beforeSend: function(){},
			success: function(data){
			    // The badge below shows the state; only interrupt the user when something is wrong.
			    if (!data.status) {
			        toastr.warning(data["message"]);
			    }
                $("#binding_status").removeClass("is-up is-down").addClass(data.status ? 'is-up' : 'is-down');
                $("#binding_status_text").text(data.message);
			},
			error: function(jqXHR, textStatus, errorThrown){
				$("#binding_status").removeClass("is-up").addClass("is-down");
				$("#binding_status_text").text(global_trans.requestFailed);
				showAjaxError(jqXHR);
			}
		});
    }
    gw_state();
    
    // Chart.js Configuration
    var timelineChart = null;
    var donutChart = null;
    var currentGrouping = 'daily';
    var lastTimeline = null;

    // Colours come from theme.css tokens so charts follow light/dark mode.
    function cssVar(name) {
        return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    }
    function applyChartTheme() {
        Chart.defaults.color = cssVar('--muted');
        Chart.defaults.borderColor = cssVar('--border');
        Chart.defaults.font.family = cssVar('--font');
    }
    applyChartTheme();
    
    // Initialize Timeline Chart
    function initTimelineChart(labels, successData, failedData) {
        var ctx = document.getElementById('timelineChart');
        if (!ctx) return;
        lastTimeline = [labels, successData, failedData];
        
        // Destroy existing chart if exists
        if (timelineChart) {
            timelineChart.destroy();
        }
        
        timelineChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [
                    {
                        label: 'Success',
                        data: successData,
                        borderColor: cssVar('--chart-success'),
                        backgroundColor: cssVar('--chart-success') + '1f',
                        borderWidth: 2,
                        tension: 0.4,
                        fill: true,
                        pointRadius: 3,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Failed',
                        data: failedData,
                        borderColor: cssVar('--chart-danger'),
                        backgroundColor: cssVar('--chart-danger') + '1f',
                        borderWidth: 2,
                        tension: 0.4,
                        fill: true,
                        pointRadius: 3,
                        pointHoverRadius: 5
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: {
                    mode: 'index',
                    intersect: false
                },
                plugins: {
                    legend: {
                        display: true,
                        position: 'top'
                    },
                    tooltip: {
                        callbacks: {
                            label: function(context) {
                                return context.dataset.label + ': ' + context.parsed.y.toLocaleString();
                            }
                        }
                    }
                },
                scales: {
                    y: {
                        beginAtZero: true,
                        ticks: {
                            callback: function(value) {
                                return value.toLocaleString();
                            }
                        }
                    },
                    x: {
                        grid: {
                            display: false
                        }
                    }
                }
            }
        });
    }
    
    // Initialize Donut Chart
    function initDonutChart(successCount, failedCount, unknownCount) {
        var ctx = document.getElementById('donutChart');
        if (!ctx) return;
        
        // Destroy existing chart if exists
        if (donutChart) {
            donutChart.destroy();
        }
        
        donutChart = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: ['Success', 'Failed', 'Unknown'],
                datasets: [{
                    data: [successCount, failedCount, unknownCount],
                    backgroundColor: [
                        cssVar('--chart-success'),
                        cssVar('--chart-danger'),
                        cssVar('--chart-neutral')
                    ],
                    borderWidth: 0,
                    hoverOffset: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false  // counts are listed under the chart
                    },
                    tooltip: {
                        callbacks: {
                            label: function(context) {
                                var label = context.label || '';
                                var value = context.parsed || 0;
                                var total = context.dataset.data.reduce((a, b) => a + b, 0);
                                var percentage = total > 0 ? ((value / total) * 100).toFixed(1) : 0;
                                return label + ': ' + value.toLocaleString() + ' (' + percentage + '%)';
                            }
                        }
                    }
                }
            }
        });
    }
    
    // Load timeline data based on grouping
    function loadTimelineData(grouping) {
        $.ajax({
            type: "GET",
            url: window.location.pathname + 'manage/',
            data: {
                s: 'submit_log_timeline',
                grouping: grouping
            },
            beforeSend: function() {
                // Show loading state
                $('.grouping-buttons button').prop('disabled', true);
            },
            success: function(data) {
                if (data.status === 'success') {
                    initTimelineChart(data.labels, data.success, data.failed);
                    currentGrouping = grouping;
                }
            },
            error: function(jqXHR, textStatus, errorThrown) {
                console.error('Failed to load timeline data:', errorThrown);
            },
            complete: function() {
                $('.grouping-buttons button').prop('disabled', false);
            }
        });
    }
    
    // Initialize charts with data from Django
    if (typeof chartData !== 'undefined') {
        // Initialize timeline chart with initial data
        initTimelineChart(
            chartData.timeline.labels,
            chartData.timeline.success,
            chartData.timeline.failed
        );
        
        // Initialize donut chart
        initDonutChart(
            chartData.donut.success,
            chartData.donut.failed,
            chartData.donut.unknown
        );
    }
    
    // Grouping button click handlers
    $('.grouping-buttons button').on('click', function() {
        var grouping = $(this).data('grouping');
        
        // Update button states
        $('.grouping-buttons button').removeClass('active');
        $(this).addClass('active');
        
        // Load new data
        loadTimelineData(grouping);
    });

    $(document).on('themechange', function() {
        applyChartTheme();
        if (lastTimeline) initTimelineChart.apply(null, lastTimeline);
        if (typeof chartData !== 'undefined') {
            initDonutChart(chartData.donut.success, chartData.donut.failed, chartData.donut.unknown);
        }
    });

    $("li.nav-item.dashboard-menu").addClass("active");
    
})(jQuery);